#!/usr/bin/env python3
"""Audit actual-core CSR induction, observational bindings and raw witnesses."""
import copy
import json
from pathlib import Path
import re
import subprocess
import sys
from csr_generate import ROOT,OUT as CSR,CSRS,sha
import csr_pipeline as pipeline
import csr_retirement as retirement
import csr_retirement_controls as controls

sys.path.insert(0,str(ROOT/'ip/rv32_core/formal'))
from imem_audit import observe_audit


def read(path):return json.loads(path.read_text())
def current(mapping):
    for name,digest in mapping.items():assert sha(Path(name))==digest,name


def proof(folder,files,macros,config,helpers,expected_assertions,clock_assumptions):
    row=read(folder/'results.json');job=folder/'prove'
    assert row['status']=='PASS' and row['returncode']==0
    assert (job/'status').read_text().split()[0]=='PASS'
    assert job.with_suffix('.sby').read_text()==config
    assert sha(job.with_suffix('.sby'))==row['config_sha256']
    expected={str(p):sha(p) for p in [*files,macros,*helpers]}
    assert row['sources']==expected
    for p in [*files,macros]:assert sha(job/'src'/p.name)==sha(p),p
    log=(job/'logfile.txt').read_text();assert sha(job/'logfile.txt')==row['log_sha256']
    assert 'returned pass for basecase' in log and 'returned pass for induction' in log
    assert 'successful proof by k-induction' in log
    model=job/'model/design_smt2.smt2';assert sha(model)==row['model_sha256']
    text=model.read_text();lines=text.splitlines()
    assertions=[l for l in lines if l.startswith('; yosys-smt2-assert ')]
    assumes=[l for l in lines if l.startswith('; yosys-smt2-assume ')]
    assert len(assertions)==expected_assertions,(folder,len(assertions))
    assert len(assumes)==clock_assumptions+1
    assert sum('$auto$formalff.cc:' in l for l in assumes)==clock_assumptions
    other=[l for l in assumes if '$auto$formalff.cc:' not in l]
    assert len(other)==1 and 'rv32_core_csr_observed.sv:' in other[0]
    line=int(re.search(r'\.sv:(\d+)\.',other[0])[1])
    core=next(p for p in files if p.name=='rv32_core_csr_observed.sv')
    assert core.read_text().splitlines()[line-1].strip()=='if(!formal_initialized)assume(reset);'
    return dict(assertions=len(assertions),clock_assumptions=clock_assumptions,
                reset_assumptions=1,model_sha256=sha(model))


def audit():
    reports={};sources={};netlists={}
    for folder in [pipeline.OUT,retirement.OUT,controls.OUT]:
        path=folder/'results.json';reports[str(path)]=sha(path)
        current(read(path)['sources']);sources.update(read(path)['sources'])
    files,macros=pipeline.prepare()
    cfg=('[options]\nmode prove\ndepth 6\ntimeout 180\n[engines]\nsmtbmc bitwuzla\n[script]\n'
        'read -formal -D SYNTHESIS -D ECOS_RVFI_CHECK '+' '.join(map(str,files))+
        '\nprep -top csr_core_formal\n[files]\n'+'\n'.join(map(str,[*files,macros]))+'\n')
    pipeline_proof=proof(pipeline.OUT,files,macros,cfg,[pipeline.PROPERTIES,Path(pipeline.__file__)],122,11)
    files,macros=retirement.prepare_retirement()
    retirement_proof=proof(retirement.OUT,files,macros,retirement.config(files,macros,6),
        [Path(retirement.__file__),Path(pipeline.__file__),pipeline.PROPERTIES],901,1)
    job=retirement.OUT/'prove'
    monitor_properties=[l for l in (job/'model/design_smt2.smt2').read_text().splitlines()
                        if l.startswith('; yosys-smt2-assert ') and 'rv32_csr_check.sv:' in l]
    assert len(monitor_properties)==476
    retirement_proof['original_monitor_assertions']=len(monitor_properties)
    a=read(job/'src/observe_before.json')['modules']['csr_core_formal']
    b=read(job/'src/observe_after.json')['modules']['csr_core_formal']
    observe_audit(a,b,retirement.bindings())
    for n in ['observe_before.json','observe_after.json']:netlists[str(job/'src'/n)]=sha(job/'src'/n)
    # The appended wires only observe independent checker state. They have no
    # driver before binding and cannot influence the original functional core.
    destinations={v for dst,_ in retirement.bindings() for v in a['netnames'][dst]['bits']}
    driven={v for c in a['cells'].values() for pin,bits in c['connections'].items()
            if c['port_directions'][pin]=='output' for v in bits}
    assert not destinations&driven
    consumers=[n for n,c in a['cells'].items() if any(v in destinations for pin,bits in c['connections'].items()
               if c['port_directions'][pin]=='input' for v in bits)]
    assert consumers and all(n.replace('\\','').startswith('$flatten'+retirement.CORE+'.') for n in consumers)
    structural_negatives=0
    for mutation in ['assertion','binding']:
        broken=copy.deepcopy(b)
        if mutation=='assertion':
            cell=next(c for n,c in broken['cells'].items() if retirement.CHECKER+'.' in n.replace('\\','')
                      and c['type']=='$check' and c['parameters']['FLAVOR']=='assert')
            cell['connections']['A']=['1']
        else:
            dest,_=retirement.bindings()[0]
            broken['netnames'][dest]['bits']=['0']*64
        try:observe_audit(a,broken,retirement.bindings())
        except AssertionError:structural_negatives+=1
        else:raise AssertionError('CSR structural audit accepted '+mutation+' mutation')
    del a,b
    record=read(controls.OUT/'results.json')
    base,macros,original=controls.generate()
    assert record['sources']=={**original,str(Path(controls.__file__)):sha(Path(controls.__file__))}
    assert [r['name'] for r in record['checks']]==['covers',*controls.MUTATIONS]
    reached=0;negatives=[]
    for row in record['checks']:
        name=row['name'];job=controls.OUT/name
        expected='PASS' if name=='covers' else 'FAIL'
        assert row['status']==expected and row['returncode']==(0 if name=='covers' else 2)
        assert (job/'status').read_text().split()[0]==expected
        current(row['sources']);files=controls.prepared(name,base)
        assert row['sources']=={str(p):sha(p) for p in [*files,macros]}
        for p in [*files,macros]:assert sha(job/'src'/p.name)==sha(p)
        assert job.with_suffix('.sby').read_text()==controls.configuration(name,files,macros)
        assert sha(job.with_suffix('.sby'))==row['config_sha256']
        assert sha(job/'logfile.txt')==row['log_sha256']
        model=job/'model/design_btor.btor';assert sha(model)==row['model_sha256']
        bad=[l for l in model.read_text().splitlines() if re.match(r'^\d+ bad ',l)]
        witnesses=sorted((job/'engine_0').glob('trace*.wit'))
        assert len(witnesses)==(14 if name=='covers' else 1)
        assert row['witnesses']=={p.name:sha(p) for p in witnesses}
        properties=set()
        for wit in witnesses:
            header=wit.read_text().splitlines()[:2]
            assert header[0]=='sat' and re.fullmatch(r'b\d+',header[1])
            prop=bad[int(header[1][1:])];properties.add(header[1])
            if name!='covers':assert 'dut.u_core.csr_checker.' in prop and 'rv32_csr_check.sv:' in prop
            process=subprocess.run([pipeline.TOOLS/'btorsim','-c',model,wit],capture_output=True,text=True,timeout=60)
            assert process.returncode==0,(wit,process.stdout,process.stderr)
        if name=='covers':
            assert len(bad)==14 and properties=={f'b{i}' for i in range(14)};reached=len(witnesses)
        else:negatives.append(dict(name=name,violated_original_monitor=prop))
    assert reached==14 and len(negatives)==4 and structural_negatives==2
    result=dict(status='PASS',full_core_csr_closed=True,proof_method='UNBOUNDED_INDUCTION',
        sources=sources,reports=reports,netlists=netlists,validator_sha256=sha(Path(__file__)),
        structural_auditors={str(ROOT/'ip/rv32_core/formal'/n):sha(ROOT/'ip/rv32_core/formal'/n)
                             for n in ['imem_audit.py','register_audit.py']},
        csr_tuples=len(CSRS),pipeline=pipeline_proof,retirement=retirement_proof,
        cover_replays=reached,rtl_negative_controls=negatives,structural_negative_controls=structural_negatives,
        functional_rtl_changed=False,datapath_cuts=[],
        assumptions=['Initial synchronous reset','Single-clock sampling convention'],
        scope='The complete original CSR retirement monitor on actual unmodified core and CSR bank, with asserted '
              'pipeline and shadow-state invariants. Covers all implemented CSR tuples, six access forms, '
              'WARL, counter half writes, trap/MRET state effects and arbitrary later resets. '
              'External responses/errors/waits and interrupt inputs remain arbitrary. '
              'Counter increment semantics additionally rely on the separately audited bank proof. '
              'This does not certify the entire privileged ISA or prove memory fairness/liveness.')
    (CSR/'retirement_acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('CSR_RETIREMENT_ACCEPTANCE_PASS covers=14 rtl_negative=4 structural_negative=2')
    return result


if __name__=='__main__':audit()
