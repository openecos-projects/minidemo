#!/usr/bin/env python3
"""Audit each actual-RTL premise before accepting its full-width SMT bridge."""
import json
from pathlib import Path
import re
import subprocess
from booth_rows import (OUT,RTL,ADDER,PROPERTIES,TOOLS,Z3,sha,sources,tasks,
                        instrument,config,observations,targets,query,n,bv,add,equal)
from booth_audit import clock_assumption
from booth_conservation import parse


def main():
    report=json.loads((OUT/'results.json').read_text())
    assert report['sources']=={str(p):sha(p) for p in sources()}
    assert len(report['checks'])==len(tasks())==3
    negatives=0
    for task,row in zip(tasks(),report['checks']):
        assert all(row[k]==v for k,v in task.items())
        job=OUT/task['name'];cfg=job.with_suffix('.sby');source=job.with_suffix('.sv')
        expected='PASS' if task['name']=='prove' else 'FAIL'
        assert row['status']==expected and row['returncode']==(0 if expected=='PASS' else 2)
        assert (job/'status').read_text().split()[0]==expected
        assert source.read_text()==instrument(task['name'])
        assert cfg.read_text()==config(task)
        assert sha(source)==sha(job/'src'/source.name)==row['source_sha256']
        assert sha(ADDER)==sha(job/'src'/ADDER.name)
        assert sha(cfg)==row['config_sha256'] and sha(job/'logfile.txt')==row['log_sha256']
        if expected=='PASS':
            model=job/'model/design_smt2.smt2';text=model.read_text()
            assert sha(model)==row['model_sha256']
            assert text.count('; yosys-smt2-assert ')==19
            assert text.count('; yosys-smt2-assume ')==1
            clock_assumption(text)
            log=(job/'logfile.txt').read_text()
            assert 'returned pass for basecase' in log and 'returned pass for induction' in log
            assert not re.search(r'implicitly declared|undriven|no driver',log,re.I)
            for name in observations():
                pattern=r'\(define-fun \|rv32_booth_wallace_n '+re.escape(name)+r'\| .*?\(_ BitVec 64\) '
                assert len(re.findall(pattern,text))==1,name
        else:
            model=job/'model/design_btor.btor';assert sha(model)==row['model_sha256']
            witnesses=sorted((job/'engine_0').glob('trace*.wit'))
            assert len(witnesses)==1 and row['witnesses']=={p.name:sha(p) for p in witnesses}
            for witness in witnesses:
                run=subprocess.run([TOOLS/'btorsim','-c',model,witness],capture_output=True,text=True,timeout=60)
                assert run.returncode==0,(witness,run.stdout,run.stderr)
            negatives+=1
    # Reconstruct every bridge against the exact separately-proven SMT.
    model=(OUT/'prove/model/design_smt2.smt2').read_text()
    jobs={**{name:(target,'unsat') for name,target in targets().items()},'premises':(None,'sat')}
    wrong=equal(add(n('ob_row0'),n('ob_fix0')),add(n('ob_weighted0'),bv(1)))
    jobs['negative_consumer']=(wrong,'sat')
    assert len(report['bridge'])==len(jobs)==6
    for row,(name,(target,expected)) in zip(report['bridge'],jobs.items()):
        cfg=OUT/(name+'.smt2');log=OUT/(name+'.log')
        assert row['name']==name and row['status']==expected
        assert cfg.read_text()==query(model,target,values=name=='negative_consumer')
        assert sha(cfg)==row['input_sha256'] and sha(log)==row['log_sha256']
        run=subprocess.run([Z3,cfg],capture_output=True,text=True,timeout=40)
        assert run.returncode==0 and run.stdout.splitlines()[0]==expected and not run.stderr
        assert '(error ' not in run.stdout
        if name=='negative_consumer':
            # Verify the returned failing candidate using Python integers.
            pairs=parse('\n'.join(run.stdout.splitlines()[1:]))
            values={expr[0]:int(value[2:],16) for expr,value in pairs}
            def v(x):return values['|rv32_booth_wallace_n '+x+'|']
            actual=(v('ob_row0')+v('ob_fix0'))%2**64
            assert actual==v('ob_weighted0')
            assert actual!=(v('ob_weighted0')+1)%2**64
    result=dict(status='PASS',sources=report['sources'],report_sha256=sha(OUT/'results.json'),
                validator_sha256=sha(Path(__file__)),
                helper_sha256={str(Path(__file__).with_name(f)):sha(Path(__file__).with_name(f))
                               for f in ['booth_audit.py','booth_conservation.py']},
                rtl_assertions=19,data_assumptions=0,bridge_queries=4,premises_satisfiable=True,
                rtl_negative_replays=negatives,consumer_negative_controls=1,
                scope='Actual-RTL 64-bit Booth corrected rows, correction prefix sums, weighted-row shifts, digit products, complete recoding and operand sign extension. Every bridge consumes the exact separately-proved SMT assertions; no source-fragment-only inference.',
                full_core_m_closed=False,
                pending='Assemble the modular row/product certificate and compose it across the registered compression stages and architectural retirement.')
    (OUT.parent/'booth_rows_acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('BOOTH_ROWS_ACCEPTANCE_PASS assertions=19 bridges=4 rtl_negative=2 consumer_negative=1')


if __name__=='__main__':main()
