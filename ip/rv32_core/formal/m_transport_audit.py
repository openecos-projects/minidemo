#!/usr/bin/env python3
"""Audit full-core M transport with the actual arithmetic engines, no cuts."""
import copy
import json
from pathlib import Path
import re
import subprocess
from m_transport import (ROOT,RTL,RVFI,BASE,CHECKED,TOOLS,OUT,PROPERTIES,MUTATIONS,
    sha,inputs,tasks,instrument,files,config,bindings)
from imem_audit import observe_audit


def read(path):return json.loads(path.read_text())


def main():
    report=read(OUT/'results.json');assert report['sources']=={str(p):sha(p) for p in inputs()}
    assert len(report['checks'])==len(tasks())==8
    proofs=0;covers=0;negatives=0;structural=0;scopes=[]
    for task,row in zip(tasks(),report['checks']):
        assert all(row[k]==v for k,v in task.items())
        name=task['name'];job=OUT/name;directory=OUT/(name+'_input');cfg=job.with_suffix('.sby')
        negative=name in MUTATIONS;expected='FAIL' if negative else 'PASS'
        assert row['status']==expected and row['returncode']==(2 if negative else 0),(name,row['status'])
        assert (job/'status').read_text().split()[0]==expected
        assert cfg.read_text()==config(task) and sha(cfg)==row['config_sha256']
        assert not re.search(r'\b(cutpoint|blackbox|chformal|delete)\b',cfg.read_text())
        generated=instrument(task)
        assert row['sources']=={str(directory/n):sha(directory/n) for n in generated}
        for n,text in generated.items():assert (directory/n).read_text()==text
        for p in [*files(task),BASE/'rvfi_macros.vh']:assert sha(p)==sha(job/'src'/p.name),p
        assert row['netlists']=={p.name:sha(p) for p in sorted((job/'src').glob('*.json'))}
        a=read(job/'src/observe_before.json')['modules']['transport_top']
        b=read(job/'src/observe_after.json')['modules']['transport_top']
        observe_audit(a,b,bindings())
        if name=='prove':
            for mutation in ['assertion','engine']:
                broken=copy.deepcopy(b)
                if mutation=='assertion':
                    selected=next(n for n,c in broken['cells'].items() if c['type']=='$check' and c['parameters']['FLAVOR']=='assert')
                    del broken['cells'][selected]
                else:
                    selected=next(n for n,c in broken['cells'].items() if 'muldiv_unit' in n and c['type']=='$dff')
                    broken['cells'][selected]['connections']['D']=['0']*len(broken['cells'][selected]['connections']['D'])
                try:observe_audit(a,broken,bindings())
                except AssertionError:structural+=1
                else:raise AssertionError('observation auditor accepted '+mutation+' mutation')
        log=job/'logfile.txt';assert sha(log)==row['log_sha256']
        if task['mode']=='prove':
            model=job/'model/design_smt2.smt2';assert sha(model)==row['model_sha256']
            text=model.read_text();logtext=log.read_text()
            assert 'returned pass for basecase' in logtext and 'returned pass for induction' in logtext
            assert 'successful proof by k-induction' in logtext
            assertions=[l for l in text.splitlines() if l.startswith('; yosys-smt2-assert ')]
            assumptions=[l for l in text.splitlines() if l.startswith('; yosys-smt2-assume ')]
            assert len(assertions)==69 and len(assumptions)==2
            assert sum('$auto$formalff.cc:' in l for l in assumptions)==1
            assert sum('rv32_core.sv:' in l for l in assumptions)==1
            assert PROPERTIES.read_text().count('assume(')==1
            assert 'if(!formal_initialized)assume(reset);' in PROPERTIES.read_text()
            proofs+=1
        else:
            model=job/'model/design_btor.btor';assert sha(model)==row['model_sha256']
            witnesses=sorted((job/'engine_0').glob('trace*.wit'))
            assert row['witnesses']=={p.name:sha(p) for p in witnesses} and witnesses
            ids=set();bad=[l for l in model.read_text().splitlines() if re.match(r'\d+ bad ',l)]
            for witness in witnesses:
                header=witness.read_text().splitlines()[:2]
                assert len(header)==2 and header[0]=='sat' and re.fullmatch(r'b\d+',header[1])
                ids.add(header[1])
                run=subprocess.run([TOOLS/'btorsim','-c',model,witness],capture_output=True,text=True,timeout=60)
                assert run.returncode==0,(witness,run.stdout,run.stderr)
            if task['mode']=='cover':
                assert len(witnesses)==len(bad)==14 and ids=={f'b{i}' for i in range(14)}
                covers+=len(witnesses)
            else:
                # Negative tests must fail a transport property, not an
                # unrelated local helper assertion in a counter or bus model.
                matched=[bad[int(n[1:])] for n in ids]
                assert all('_input_rv32_core_sv_' in line for line in matched),(name,matched)
                scopes.append(dict(name=name,properties=matched));negatives+=1
    assert (proofs,covers,negatives,structural)==(1,14,6,2)
    result=dict(status='PASS',sources=report['sources'],report_sha256=sha(OUT/'results.json'),
        validator_sha256=sha(Path(__file__)),observation_auditor_sha256=sha(Path(__file__).with_name('imem_audit.py')),
        alias_auditor_sha256=sha(Path(__file__).with_name('register_audit.py')),
        proofs=proofs,assertions=69,assumptions=2,cover_replays=covers,rtl_negative_controls=negatives,
        structural_negative_controls=structural,negative_properties=scopes,
        no_functional_rtl_edits=True,no_arithmetic_cutpoints=True,
        scope='Actual full-core M decode, exclusive engine request, input sign selection and actual operand latches, '
              'stalled input stability, engine result-half selection, pipeline forwarding to architectural destination, '
              'PC/operand trace/no-memory side effects, arbitrary-reset cancellation; unbounded induction with only '
              'initial reset and tool clock sampling assumptions. This is a transport proof, not result==ISA arithmetic; '
              'the eight full-core M-result obligations are closed separately by m_extension_close.py.')
    (OUT.parent/'m_transport_acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('M_TRANSPORT_ACCEPTANCE_PASS assertions=69 covers=14 rtl_negative=6 structural_negative=2 no_datapath_cuts')


if __name__=='__main__':main()
