#!/usr/bin/env python3
"""Audit source-only observations, sound overapproximation and raw witnesses."""
import copy
import json
from pathlib import Path
import re
import subprocess
from register_flow import (ROOT,OUT,RTL,BASE,TOOLS,PROPERTIES,ORIGINAL,CHECKED,RVFI,
    CUT,BINDINGS,MUTATIONS,sha,inputs,tasks,instrument,config)


def read(path):return json.loads(path.read_text())
def metadata(obj):return {k:v for k,v in obj.items() if k not in ['bits','connections']}


def compare_aliases(a,b,pairs=()):
    """Exact netlist identity modulo ONLY the explicitly added observation aliases."""
    assert a.keys()==b.keys() and a['attributes']==b['attributes']
    assert a['netnames'].keys()==b['netnames'].keys()
    parent={}
    def find(v):
        if v not in parent:parent[v]=v
        if parent[v]!=v:parent[v]=find(parent[v])
        return parent[v]
    for dest,source in pairs:
        left=a['netnames'][dest]['bits'];right=a['netnames'][source]['bits'];assert len(left)==len(right)
        for l,r in zip(left,right):
            assert isinstance(l,int) and isinstance(r,int)
            parent[find(l)]=find(r)
    forward={};reverse={};mapping={}
    for name,wire in a['netnames'].items():
        other=b['netnames'][name];assert metadata(wire)==metadata(other) and len(wire['bits'])==len(other['bits'])
        for old,new in zip(wire['bits'],other['bits']):
            key=find(old)
            if isinstance(old,str):assert old==new
            if key in forward:assert forward[key]==new,(name,old,new)
            if new in reverse:assert reverse[new]==key,(name,old,new)
            forward[key]=new;reverse[new]=key;mapping[old]=new
    assert a['ports'].keys()==b['ports'].keys()
    for name,port in a['ports'].items():
        assert {**port,'bits':[mapping.get(v,v) for v in port['bits']]}==b['ports'][name]
    return mapping


def observation_audit(a,b):
    extra=set(b['netnames'])-set(a['netnames'])
    assert len(extra)==len(BINDINGS) and all(n.startswith('$auto$connect.cc:') for n in extra)
    unused={v for n in extra for v in b['netnames'][n]['bits']}
    connected={v for c in b['cells'].values() for bits in c['connections'].values() for v in bits}
    connected|={v for p in b['ports'].values() for v in p['bits']}
    assert not unused&connected
    trimmed={**b,'netnames':{n:b['netnames'][n] for n in a['netnames']}}
    mapping=compare_aliases(a,trimmed,BINDINGS)
    assert a['cells'].keys()==b['cells'].keys()
    for name,cell in a['cells'].items():
        assert {**cell,'connections':{pin:[mapping.get(v,v) for v in bits]
            for pin,bits in cell['connections'].items()}}==b['cells'][name],name


def cut_audit(a,b):
    # cutpoint adds one anonymous net, so exclude only its additional name from
    # alias normalization; all original named wires must still be present.
    assert set(a['netnames'])<=set(b['netnames'])
    trimmed={**b,'netnames':{name:b['netnames'][name] for name in a['netnames']}}
    mapping=compare_aliases(a,trimmed)
    cut=set(a['netnames'][CUT]['bits']);assert len(cut)==32 and all(isinstance(v,int) for v in cut)
    assert set(a['cells'])<=set(b['cells']);extra=set(b['cells'])-set(a['cells']);assert len(extra)==1
    added=b['cells'][extra.pop()]
    assert added['type']=='$anyseq' and int(added['parameters']['WIDTH'],2)==32
    assert added['connections']=={'Y':b['netnames'][CUT]['bits']}
    detached=[]
    for name,cell in a['cells'].items():
        other=b['cells'][name];assert metadata(cell)==metadata(other)
        assert cell['connections'].keys()==other['connections'].keys()
        for pin,bits in cell['connections'].items():
            actual=other['connections'][pin];assert len(bits)==len(actual)
            for old,new in zip(bits,actual):
                if new!=mapping.get(old,old):
                    assert old in cut and cell['port_directions'][pin]=='output',name
                    detached.append((old,new))
    assert len(detached)==32 and {old for old,new in detached}==cut
    orphans={new for old,new in detached};assert len(orphans)==32 and not orphans&set(mapping.values())
    used={v for c in b['cells'].values() for pin,bits in c['connections'].items()
        if c['port_directions'][pin]=='input' for v in bits}
    assert not used&orphans
    # Every old cell/constraint/consumer survives; only its result driver is
    # detached. Choosing anyseq equal to that result reproduces every concrete
    # execution. A PASS therefore applies to the original RTL as well.


def main():
    report=read(OUT/'results.json');assert report['sources']=={str(p):sha(p) for p in inputs()}
    assert len(report['checks'])==len(tasks())==8
    proofs=[];covers=0;negatives=0;models={};structural_controls=0
    # Match the stock generator's normal read -sv preprocessing. SYNTHESIS
    # omits only local fetch/SRT assertions, whose separate proofs remain part
    # of acceptance. -formal additionally enables counter helper assertions.
    guards=[]
    for p in RTL.glob('*.sv'):
        if '`ifndef SYNTHESIS' in p.read_text():guards.append(p.name)
    assert sorted(guards)==['rv32_fetch.sv','rv32_srt4.sv']
    for task,row in zip(tasks(),report['checks']):
        assert all(row[k]==v for k,v in task.items())
        name=task['name'];job=OUT/name;directory=OUT/(name+'_input');cfg=job.with_suffix('.sby')
        negative=name in MUTATIONS;expected='FAIL' if negative else 'PASS'
        assert row['status']==expected and row['returncode']==(2 if negative else 0),(name,row['status'])
        assert (job/'status').read_text().split()[0]==expected
        assert cfg.read_text()==config(task) and sha(cfg)==row['config_sha256']
        files=instrument(task)
        assert row['sources']=={str(directory/n):sha(directory/n) for n in files}
        for n,text in files.items():
            assert (directory/n).read_text()==text
            assert sha(directory/n)==sha(job/'src'/n)
        for p in [*RTL.glob('*.sv'),RVFI/'rv32_rvfi.sv',RVFI/'formal_wrapper.sv',CHECKED,BASE/'rvfi_macros.vh']:
            if p.name not in files:assert sha(p)==sha(job/'src'/p.name)
        if task['stock']:
            for n in ['rvfi_reg_check.sv','rvfi_channel.sv']:assert sha(BASE/n)==sha(job/'src'/n)
            original=ORIGINAL.read_text()
            for n,body in re.findall(r'\[file ([^]]+)\]\n(.*?)(?=\n\[file |\Z)',original,re.S):
                assert (job/'src'/n).read_text().rstrip()==body.rstrip()
        assert row['netlists']=={p.name:sha(p) for p in sorted((job/'src').glob('*.json'))}
        top='rvfi_testbench' if task['stock'] else 'register_top'
        if task['stock']:
            observation_audit(read(job/'src/observe_before.json')['modules'][top],read(job/'src/observe_after.json')['modules'][top])
        before=read(job/'src/original.json')['modules'][top];after=read(job/'src/abstract.json')['modules'][top]
        cut_audit(before,after)
        if name=='stock':
            # Deliberately deleting an original assertion or restricting the
            # arbitrary result must be rejected by the structural auditor.
            for action in ['assertion','anyseq']:
                broken=copy.deepcopy(after)
                if action=='assertion':
                    candidates=[n for n,c in broken['cells'].items() if c['type']=='$check'
                        and c['parameters'].get('FLAVOR')=='assert' and 'checker_inst' in n]
                else:candidates=[n for n,c in broken['cells'].items() if c['type']=='$anyseq']
                assert candidates
                if action=='assertion':del broken['cells'][candidates[0]]
                else:
                    target=next(n for n in set(after['cells'])-set(before['cells']))
                    broken['cells'][target]['type']='$anyconst'
                try:cut_audit(before,broken)
                except AssertionError:structural_controls+=1
                else:raise AssertionError('structural auditor accepted '+action+' corruption')
        log=job/'logfile.txt';assert sha(log)==row['log_sha256']
        model=job/'model'/('design_smt2.smt2' if task['mode']=='prove' else 'design_btor.btor')
        assert sha(model)==row['model_sha256'];models[name]=sha(model)
        if task['mode']=='prove':
            log_text=log.read_text();text=model.read_text()
            assert 'returned pass for basecase' in log_text and 'returned pass for induction' in log_text
            assert 'successful proof by k-induction' in log_text
            assumptions=[l for l in text.splitlines() if l.startswith('; yosys-smt2-assume ')]
            assert text.count('; yosys-smt2-assert ')==(41 if task['stock'] else 36)
            # Only the sampling convention, initial reset, and original stock
            # checker/testbench assumptions are allowed; no data constraints.
            assert len(assumptions)==(5 if task['stock'] else 2),(name,assumptions)
            assert sum('$auto$formalff.cc:' in l for l in assumptions)==1
            assert sum('rv32_core.sv:' in l for l in assumptions)==1
            if task['stock']:
                assert sum('rvfi_reg_check.sv:' in l for l in assumptions)==2
                assert sum('rvfi_testbench.sv:' in l for l in assumptions)==1
                assert sum('rvfi_reg_check.sv:' in l for l in text.splitlines() if l.startswith('; yosys-smt2-assert '))==2
            proofs.append(dict(name=name,assertions=text.count('; yosys-smt2-assert '),assumptions=len(assumptions)))
        else:
            witnesses=sorted((job/'engine_0').glob('trace*.wit'))
            assert row['witnesses']=={p.name:sha(p) for p in witnesses} and witnesses
            for witness in witnesses:
                replay=subprocess.run([TOOLS/'btorsim','-c',model,witness],capture_output=True,text=True,timeout=60)
                assert replay.returncode==0,(name,witness,replay.stdout,replay.stderr)
            if negative:negatives+=1
            else:
                count=2 if task['stock'] else 10
                assert len(witnesses)==count
                assert {p.read_text().splitlines()[1] for p in witnesses}=={f'b{k}' for k in range(count)}
                covers+=count
    assert structural_controls==2
    result=dict(status='PASS',sources=report['sources'],report_sha256=sha(OUT/'results.json'),
        validator_sha256=sha(Path(__file__)),proofs=proofs,cover_replays=covers,rtl_negative_controls=negatives,
        structural_negative_controls=structural_controls,model_sha256=models,
        stock_check='reg_ch0',stock_config_sha256=sha(ORIGINAL),functional_rtl_changed=False,
        scope='Unbounded register dataflow with arbitrary resets; unchanged stock RVFI register assertions at cycle 24, '
              'proved by induction. Exactly one audited arbitrary x_result driver overapproximates all arithmetic results; '
              'no instruction/operand/wait/IRQ restrictions. Arithmetic correctness remains a separate obligation.')
    (OUT.parent/'register_flow_acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('REGISTER_FLOW_ACCEPTANCE_PASS proofs=2 covers=12 rtl_negative=4 structural_negative=2')


if __name__=='__main__':main()
