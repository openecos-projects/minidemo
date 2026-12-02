#!/usr/bin/env python3
"""Audit exact instruction-flow observations, overapproximation and witnesses."""
import copy
import json
from pathlib import Path
import re
import subprocess
from imem_flow import (ROOT,RTL,RVFI,BASE,CHECKED,TOOLS,OUT,CONFIGS,PROPERTIES,MUTATIONS,
    sha,inputs,tasks,instrument,config,bindings,canonical)
from register_audit import compare_aliases,cut_audit


def read(path):return json.loads(path.read_text())


def observe_audit(a,b,pairs):
    extra=set(b['netnames'])-set(a['netnames'])
    assert len(extra)==len(pairs) and all(n.startswith('$auto$connect.cc:') for n in extra)
    unused={v for n in extra for v in b['netnames'][n]['bits']}
    connected={v for c in b['cells'].values() for bits in c['connections'].values() for v in bits}
    connected|={v for p in b['ports'].values() for v in p['bits']}
    assert not unused&connected
    mapping=compare_aliases(a,{**b,'netnames':{n:b['netnames'][n] for n in a['netnames']}},pairs)
    assert a['cells'].keys()==b['cells'].keys()
    for name,cell in a['cells'].items():
        assert {**cell,'connections':{pin:[mapping.get(v,v) for v in bits]
            for pin,bits in cell['connections'].items()}}==b['cells'][name],name


def constant_covers(model):
    """Prove constant-false cover terms directly on the unmodified BTOR DAG.

    The stock fault checker emits a cover for each bus channel. Channel one
    has bus_insn=0 (it is data-only), so its cover EN is literally zero.
    Accept only a direct 1-bit zero or an AND with such a zero, not a bounded
    UNSAT result or a solver timeout. All other covers need raw witnesses.
    """
    lines=[l.split(';',1)[0].split() for l in model.read_text().splitlines() if l and not l.startswith(';')]
    nodes={a[0]:a for a in lines if a};bad=[a for a in lines if a and a[1]=='bad']
    def zero(node):
        a=nodes[node]
        if a[1]=='const':return nodes[a[2]][1:]==['sort','bitvec','1'] and a[3]=='0'
        if a[1]=='and':return zero(a[3]) or zero(a[4])
        return False
    excluded={f'b{i}':a for i,a in enumerate(bad) if zero(a[2])}
    return bad,excluded


def replay(job,row,mode):
    model=job/'model/design_btor.btor';assert sha(model)==row['model_sha256']
    traces=sorted((job/'engine_0').glob('trace*.wit'))
    assert row['witnesses']=={p.name:sha(p) for p in traces}
    properties=set();replayed=[];unsat=[]
    for witness in traces:
        header=witness.read_text().splitlines()[:2]
        if header==['unsat']:
            assert mode=='cover';unsat.append(witness.name);continue
        assert len(header)==2 and header[0]=='sat' and re.fullmatch(r'b\d+',header[1]),(job,witness,header)
        process=subprocess.run([TOOLS/'btorsim','-c',model,witness],capture_output=True,text=True,timeout=60)
        assert process.returncode==0,(witness,process.stdout,process.stderr)
        properties.add(header[1]);replayed.append(witness.name)
    return properties,replayed,unsat


def main():
    report=read(OUT/'results.json');assert report['sources']=={str(p):sha(p) for p in inputs()}
    assert len(report['checks'])==len(tasks())==9
    proofs=[];covers=0;negatives=0;dead=[];structural_controls=0
    for task,row in zip(tasks(),report['checks']):
        assert all(row[k]==v for k,v in task.items())
        name=task['name'];job=OUT/name;directory=OUT/(name+'_input');cfg=job.with_suffix('.sby')
        assert cfg.read_text()==config(task) and sha(cfg)==row['config_sha256']
        assert (job/'status').read_text().split()[0]==row['status']
        files=instrument(task)
        assert row['sources']=={str(directory/n):sha(directory/n) for n in files}
        for n,text in files.items():
            assert (directory/n).read_text()==text and sha(directory/n)==sha(job/'src'/n)
        for p in [*RTL.glob('*.sv'),RVFI/'rv32_rvfi.sv',RVFI/'formal_wrapper.sv',CHECKED,
            BASE/'rvfi_macros.vh',BASE/'rvfi_channel.sv',BASE/'rvfi_testbench.sv',
            BASE/('rvfi_bus_imem_fault_check.sv' if task['fault'] else 'rvfi_bus_imem_check.sv')]:
            if p.name not in files:assert sha(p)==sha(job/'src'/p.name),p
        original=(CONFIGS/(canonical(task['fault'])+'.sby')).read_text()
        for n,body in re.findall(r'\[file ([^]]+)\]\n(.*?)(?=\n\[file |\Z)',original,re.S):
            assert (job/'src'/n).read_text().rstrip()==body.rstrip()
        assert row['netlists']=={p.name:sha(p) for p in sorted((job/'src').glob('*.json'))}
        a=read(job/'src/observe_before.json')['modules']['rvfi_testbench']
        b=read(job/'src/observe_after.json')['modules']['rvfi_testbench']
        observe_audit(a,b,bindings(task['fault']))
        before=read(job/'src/original.json')['modules']['rvfi_testbench']
        after=read(job/'src/abstract.json')['modules']['rvfi_testbench'];cut_audit(before,after)
        if name=='data_prove':
            # Reject a disconnected observation and a removed original checker
            # assertion. Neither may be hidden by the result abstraction.
            broken=copy.deepcopy(b)
            cell=next(c for c in broken['cells'].values() if c['type']=='$check'
                and c['parameters']['FLAVOR']=='assert' and c['connections']['A']!=['1'])
            cell['connections']['A']=['1']
            try:observe_audit(a,broken,bindings(False))
            except AssertionError:structural_controls+=1
            else:raise AssertionError('observation audit accepted changed property')
            broken=copy.deepcopy(after)
            cell=next(n for n,c in broken['cells'].items() if c['type']=='$check'
                and c['parameters']['FLAVOR']=='assert' and 'checker_inst' in n)
            del broken['cells'][cell]
            try:cut_audit(before,broken)
            except AssertionError:structural_controls+=1
            else:raise AssertionError('cut audit accepted missing stock assertion')
        log=job/'logfile.txt';assert sha(log)==row['log_sha256']
        if task['mode']=='prove':
            assert row['status']=='PASS' and row['returncode']==0
            model=job/'model/design_smt2.smt2';assert sha(model)==row['model_sha256']
            text=model.read_text();logtext=log.read_text()
            assert 'returned pass for basecase' in logtext and 'returned pass for induction' in logtext
            assert 'successful proof by k-induction' in logtext
            assertions=[l for l in text.splitlines() if l.startswith('; yosys-smt2-assert ')]
            assumptions=[l for l in text.splitlines() if l.startswith('; yosys-smt2-assume ')]
            assert len(assertions)==(52 if task['fault'] else 48)
            assert len(assumptions)==(19 if task['fault'] else 35)
            checker='rvfi_bus_imem_fault_check.sv:' if task['fault'] else 'rvfi_bus_imem_check.sv:'
            assert sum(checker in l for l in assertions)==(6 if task['fault'] else 2)
            assert sum(checker in l for l in assumptions)==len(assumptions)-2
            assert sum('rvfi_testbench.sv:' in l for l in assumptions)==1
            assert sum('$auto$formalff.cc:' in l for l in assumptions)==1
            proofs.append(dict(name=canonical(task['fault']),assertions=len(assertions),assumptions=len(assumptions)))
        elif task['mode']=='cover':
            properties,witnesses,unsat=replay(job,row,'cover')
            bad,excluded=constant_covers(job/'model/design_btor.btor')
            assert len(bad)==(10 if task['fault'] else 9)
            assert properties=={f'b{i}' for i in range(len(bad))}-set(excluded)
            assert len(witnesses)==9
            if task['fault']:
                assert len(excluded)==1 and len(unsat)==1
                assert all('checker_inst__cover_rvfi_bus_imem_fault_check_sv_55_' in a[3] for a in excluded.values())
                assert row['status']=='FAIL' and row['returncode']==2
                dead.append(dict(task=name,properties=excluded,reason='stock cover on the data-only bus has constant-zero enable',
                    model_sha256=sha(job/'model/design_btor.btor')))
            else:assert not excluded and not unsat and row['status']=='PASS' and row['returncode']==0
            covers+=len(witnesses)
        else:
            assert name in MUTATIONS and row['status']=='FAIL' and row['returncode']==2
            properties,witnesses,unsat=replay(job,row,'bmc');assert properties and witnesses and not unsat
            negatives+=1
    assert structural_controls==2
    result=dict(status='PASS',sources=report['sources'],report_sha256=sha(OUT/'results.json'),
        validator_sha256=sha(Path(__file__)),structural_auditor_sha256=sha(PROPERTIES/'register_audit.py'),
        proofs=proofs,cover_replays=covers,constant_false_covers=dead,rtl_negative_controls=negatives,
        structural_negative_controls=structural_controls,functional_rtl_changed=False,
        stock_configs={canonical(f):sha(CONFIGS/(canonical(f)+'.sby')) for f in [False,True]},
        scope='Unchanged stock RVFI instruction bus and instruction-fault assertions at cycle 24 proved by induction; '
              'buffer/align/pipeline invariants asserted at every cycle. Original symbolic memory assumptions and reset '
              'retained, no added assumptions. One structurally audited arbitrary x_result driver broadens arithmetic values. '
              '18 reachable covers replayed; one original data-channel cover proved constant-false, not counted as reached.')
    (OUT.parent/'imem_flow_acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('IMEM_FLOW_ACCEPTANCE_PASS proofs=2 covers=18 constant_false=1 rtl_negative=5 structural_negative=2')


if __name__=='__main__':main()
