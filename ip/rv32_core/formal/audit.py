#!/usr/bin/env python3
"""Audit arithmetic protocol proofs and replay their original BTOR covers."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import argparse,hashlib,json,re,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
TOOL=Path(str(formal_bin() / 'btorsim'))


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def replay(model,witness):
    return subprocess.run([str(TOOL),'-c',str(model),str(witness)],capture_output=True,text=True,timeout=60)


def observations(job):
    """Check that helper properties only observe undriven monitor wires."""
    before=job/'src/observe_before.json';after=job/'src/observe_after.json'
    left=json.loads(before.read_text())['modules'];right=json.loads(after.read_text())['modules']
    assert left.keys()==right.keys()
    for name in left:
        if name!='muldiv_protocol':assert left[name]==right[name]
    a=left['muldiv_protocol'];b=right['muldiv_protocol']
    assert a.keys()==b.keys() and a['cells'].keys()==b['cells'].keys()
    assert a['netnames'].keys()<=b['netnames'].keys()
    added=b['netnames'].keys()-a['netnames'].keys()
    used={bit for c in b['cells'].values() for bits in c['connections'].values() for bit in bits}
    used.update(bit for p in b['ports'].values() for bit in p['bits'])
    assert len(added)==6
    for name in added:
        assert name.startswith('$auto$connect.cc:33:unset_drivers$')
        assert not set(b['netnames'][name]['bits'])&used
    observed=[]
    for signal in ['state','iteration','abs_a','abs_b','magnitude_a','magnitude_b']:
        observer='invariants.observe_'+signal;actual='division.dut.'+signal
        bits=a['netnames'][observer]['bits'];observed.extend(bits)
        assert b['netnames'][observer]['bits']==b['netnames'][actual]['bits']
        for c in a['cells'].values():
            for port,direction in c['port_directions'].items():
                if direction in ['output','inout']:assert not set(bits)&set(c['connections'][port])
        assert not any(set(bits)&set(p['bits']) for p in a['ports'].values())
    mapping={}
    for name,wire in a['netnames'].items():
        target=b['netnames'][name]
        assert {k:v for k,v in wire.items() if k!='bits'}=={k:v for k,v in target.items() if k!='bits'}
        assert len(wire['bits'])==len(target['bits'])
        for old,new in zip(wire['bits'],target['bits']):
            if old in mapping:assert mapping[old]==new
            mapping[old]=new
    # No two original functional nets may be merged; only the previously
    # undriven observer wires may become aliases of existing DUT nets.
    functional=[v for k,v in mapping.items() if isinstance(k,int) and k not in observed]
    assert len(functional)==len(set(functional))
    for name,cell in a['cells'].items():
        target=b['cells'][name]
        assert {k:v for k,v in cell.items() if k!='connections'}=={k:v for k,v in target.items() if k!='connections'}
        assert {pin:[mapping.get(bit,bit) for bit in bits] for pin,bits in cell['connections'].items()}==target['connections']
    assert {name:{**p,'bits':[mapping.get(x,x) for x in p['bits']]} for name,p in a['ports'].items()}==b['ports']
    properties=[c for c in b['cells'].values() if c['type']=='$check']
    counts={flavor:sum(c['parameters']['FLAVOR']==flavor for c in properties) for flavor in ['assert','assume','cover']}
    assert counts=={'assert':26,'assume':1,'cover':4},counts
    return {'before_sha256':sha(before),'after_sha256':sha(after),'properties':counts,'functional_connections_preserved':True}


def directed_deadline(job):
    """Supply only free inputs; find the first legal full-length/zero witness."""
    model=job/'model/design_btor.btor'
    mapping=json.loads((job/'model/design_btor.ywb').read_text())
    template=(job/'engine_0/trace0.wit').read_text()
    initial=template.split('#0\n',1)[1].split('@0\n',1)[0]
    records=[s.split() for s in model.read_text().splitlines() if s and not s.startswith(';')]
    ids=[int(r[0]) for r in records if r[1]=='state']
    assigned={int(r[3]) for r in records if r[1] in ['init','next']}
    free={i:v for i,v in enumerate(mapping['states']) if ids[i] not in assigned}
    result=[]
    # The cover statements are sampled in a posedge process, so the BTOR bad
    # signal is one frame after ready. Acceptance occurs in input frame 1.
    for kind,operand_a,operand_b,expected in [('long',0x7fffffff,1,24),('zero',0x7fffffff,0,3),('short',1,2,6)]:
        zero=operand_b==0
        property_index=1 if zero else 0
        path=job/(kind+'_direct.wit')
        for bound in range(1,expected+1):
            lines=['sat',f'b{property_index}']
            for step in range(bound+1):
                lines.append(f'#{step}')
                if step==0:lines.extend(initial.strip().splitlines())
                else:
                    for index,values in free.items():
                        assert isinstance(values,list) and len(values)==1
                        signal=values[0]['path'][-1].lstrip('\\');width=values[0]['width']
                        value={'a':operand_a,'b':operand_b,'start':1}.get(signal,0)
                        lines.append(f'{index} {value:0{width}b}')
                lines.append(f'@{step}')
                for index,values in enumerate(mapping['inputs']):
                    lines.append(f'{index} '+ '0'*values[0]['width'])
            lines.append('.');path.write_text('\n'.join(lines)+'\n')
            attempt=replay(model,path)
            if attempt.returncode==0:break
        assert bound==expected and attempt.returncode==0,(zero,bound,attempt.stderr)
        starts=[i for i,v in free.items() if v[0]['path'][-1].lstrip('\\')=='start']
        assert len(starts)==1
        invalid=path.with_suffix('.negative.wit')
        negative,count=re.subn(rf'^{starts[0]} 1$',f'{starts[0]} 0',path.read_text(),flags=re.M)
        assert count>=bound
        invalid.write_text(negative)
        rejected=replay(model,invalid)
        assert rejected.returncode!=0,'checker accepted a completion with no request'
        assert 'claimed bad state property' in rejected.stderr and 'not reached' in rejected.stderr
        result.append({'kind':kind,'divisor_zero':zero,'first_registered_cover_frame':bound,'accepted_request_frame':1,
                       'cover_sample_delay_frames':1,'response_edges_including_acceptance':bound-2,'witness_sha256':sha(path),
                       'negative_control':{'witness_sha256':sha(invalid),'returncode':rejected.returncode,
                                           'diagnostic':rejected.stdout+rejected.stderr}})
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--allow-incomplete',action='store_true')
    args=parser.parse_args()
    evidence=[];pending=[]
    for directory in ['formal_muldiv_protocol','formal_div_deadline']:
        base=ROOT/'build/rv32_core'/directory;report=json.loads((base/'results.json').read_text())
        for name,digest in report['sources'].items():assert sha(Path(name))==digest,name
        for row in report['checks']:
            job=base/row['job'];config=job.with_suffix('.sby')
            assert sha(config)==row['config_sha256']
            assert (job/'status').read_text().split()[0]==row['status']
            for name,digest in report['sources'].items():
                source=Path(name)
                if source.suffix=='.sv':assert sha(job/'src'/source.name)==digest,(job,source)
            if row['status']!='PASS':
                assert row['status']=='TIMEOUT',row
                pending.append({'task':str(job.relative_to(ROOT)),'status':row['status']});continue
            assert row['returncode']==0
            item={'task':str(job.relative_to(ROOT)),'status':'PASS','sources':report['sources'],'scope':report['scope']}
            if directory=='formal_muldiv_protocol' and row['job'].startswith('div_'):
                item['observations']=observations(job)
            if 'cover' in row['job']:
                expected=3 if row['job']=='mul_cover' else 4
                model=job/'model/design_btor.btor';witnesses=sorted((job/'engine_0').glob('trace*.wit'))
                assert len(witnesses)==expected
                properties=set();checked=[]
                for witness in witnesses:
                    header=witness.read_text().splitlines()[:2];assert header[0]=='sat'
                    properties.add(header[1]);run=replay(model,witness)
                    assert run.returncode==0,(witness,run.stderr)
                    checked.append({'name':witness.name,'sha256':sha(witness)})
                assert properties=={f'b{i}' for i in range(expected)}
                item.update(model_sha256=sha(model),witnesses=checked)
            else:
                text=config.read_text();assert 'mode prove\n' in text
                log=(job/'logfile.txt').read_text()
                if row['job']=='div_prove':
                    assert '\nsmtbmc bitwuzla\n' in text
                    assert 'returned pass for basecase' in log and 'returned pass for induction' in log
                    assert 'successful proof by k-induction' in log
                    model=job/'model/design_smt2.smt2'
                    item.update(model_sha256=sha(model),method='k-induction')
                else:
                    assert '\nabc pdr\n' in text and 'engine_0 (abc pdr) returned PASS' in log
                    model=job/'model/design_aiger.aig'
                    with model.open('rb') as stream:header=stream.readline().decode().split()
                    # AIGER M I L O A B C J F: safety properties and reset assumptions.
                    assert header[0]=='aig' and int(header[6])==(5 if row['job']=='mul_prove' else 7)
                    assert int(header[7])==2
                    item.update(model_sha256=sha(model),bad_properties=int(header[6]),constraints=int(header[7]),method='PDR')
            evidence.append(item)
    assert len(evidence)+len(pending)==6
    directed=directed_deadline(ROOT/'build/rv32_core/formal_div_deadline/cover')
    out=ROOT/'build/rv32_core/arithmetic_protocol_acceptance.json'
    out.write_text(json.dumps({'evidence':evidence,'pending':pending,'directed_deadline':directed,
        'validator_sha256':sha(Path(__file__)),'btorsim_sha256':sha(TOOL.parent.parent/'libexec/btorsim'),
        'scope':'multiplier exact 4-edge protocol; divider exact 1/4/22-edge protocol and zero-divide result; no general result equivalence'},indent=2)+'\n')
    print('ARITHMETIC_PROTOCOL_'+('PARTIAL' if pending else 'PASS'),f'unbounded_proofs={sum("method" in e for e in evidence)} cover_witnesses=11 directed_deadlines={len(directed)} pending={len(pending)}')
    assert not pending or args.allow_incomplete,'unproven task; use --allow-incomplete only for a partial report'


if __name__=='__main__':main()
