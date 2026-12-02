#!/usr/bin/env python3
"""Audit unmodified multiplier observations, proof scope and raw witnesses."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
from booth_math import OUT,RTL,ADDER,PROPERTIES,TOOLS,MUTATIONS,tasks,instrument,config

ASSERTIONS=[2,18,6,4,3,2,2,1,1,26]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clock_assumption(text):
    """The automatic single-clock assumption constrains only clk, never data."""
    lines=text.splitlines()
    declarations=[line for line in lines if line.endswith('; \\clk') and line.startswith('(declare-fun ')]
    assert len(declarations)==1
    clock=re.fullmatch(r'\(declare-fun \|([^|]+)\| \(\|rv32_booth_wallace_s\|\) Bool\) ; \\clk',declarations[0])
    assert clock
    inverted=[line for line in lines if f'(bvnot (ite (|{clock[1]}| state) #b1 #b0))' in line]
    assert len(inverted)==1
    inv=re.fullmatch(r'\(define-fun \|([^|]+)\| \(\(state \|rv32_booth_wallace_s\|\)\) '
                     r'\(_ BitVec 1\) \(bvnot \(ite \(\|'+re.escape(clock[1])+r'\| state\) #b1 #b0\)\)\) ; .*',inverted[0])
    assert inv
    generated=[i for i,line in enumerate(lines) if line.startswith('; yosys-smt2-assume ') and '$auto$formalff.cc:' in line]
    assert len(generated)==1
    definition=lines[generated[0]+1]
    assert re.fullmatch(r'\(define-fun \|rv32_booth_wallace_u \d+\| \(\(state \|rv32_booth_wallace_s\|\)\) Bool '
                        r'\(or \(= \(\(_ extract 0 0\) \(\|'+re.escape(inv[1])+r'\| state\)\) #b1\) \(not true\)\)\) ; '
                        r'\$auto\$formalff.cc:.*',definition),definition


def main():
    report_path=OUT/'results.json'
    report=json.loads(report_path.read_text())
    expected_sources=[RTL,ADDER,PROPERTIES,Path(__file__).with_name('booth_math.py')]
    assert report['sources']=={str(p):sha(p) for p in expected_sources}
    expected_tasks=tasks()
    assert len(report['checks'])==len(expected_tasks)==15
    proof_count=0;cover_count=0;negative_count=0
    for task,row in zip(expected_tasks,report['checks']):
        assert all(row[k]==v for k,v in task.items())
        name=task['name'];job=OUT/name
        expected='FAIL' if name in MUTATIONS else 'PASS'
        assert row['status']==expected and row['returncode']==(2 if name in MUTATIONS else 0)
        assert (job/'status').read_text().split()[0]==expected
        source=job.with_suffix('.sv');cfg=job.with_suffix('.sby')
        # Recreate every input, rather than accepting an arbitrary hashed copy.
        assert source.read_text()==instrument(task)
        assert cfg.read_text()==config(task)
        assert sha(source)==row['source_sha256']==sha(job/'src'/source.name)
        assert sha(cfg)==row['config_sha256']
        assert sha(ADDER)==sha(job/'src'/ADDER.name)
        log=job/'logfile.txt';assert sha(log)==row['log_sha256']
        if task['mode']=='prove':
            model=job/'model/design_smt2.smt2'
            text=model.read_text();assert sha(model)==row['model_sha256']
            assert text.count('; yosys-smt2-assert ')==row['assertions']==ASSERTIONS[task['part']]
            # SBY adds a clk=0 sampling convention when lowering posedge DFFs.
            # Only transfer checking adds the source-level initial reset.
            assert text.count('; yosys-smt2-assume ')==row['assumptions']==(2 if task['part']==9 else 1)
            clock_assumption(text)
            log_text=log.read_text()
            assert 'returned pass for basecase' in log_text and 'returned pass for induction' in log_text
            assert 'successful proof by k-induction' in log_text
            proof_count+=1
        else:
            model=job/'model/design_btor.btor';assert sha(model)==row['model_sha256']
            witnesses=sorted((job/'engine_0').glob('trace*.wit'))
            assert len(witnesses)==(7 if name=='cover' else 1)
            assert row['witnesses']=={p.name:sha(p) for p in witnesses}
            for witness in witnesses:
                replay=subprocess.run([TOOLS/'btorsim','-c',model,witness],capture_output=True,text=True,timeout=60)
                assert replay.returncode==0,(witness,replay.stdout,replay.stderr)
            if name=='cover':
                assert {p.read_text().splitlines()[1] for p in witnesses}=={f'b{k}' for k in range(7)}
                cover_count+=len(witnesses)
            else:
                negative_count+=1
    result=dict(status='PASS',sources=report['sources'],reports={str(report_path):sha(report_path)},
        validator_sha256=sha(Path(__file__)),proofs=proof_count,cover_replays=cover_count,
        negative_controls=negative_count,no_functional_rtl_edits=True,no_datapath_cutpoints=True,
        scope=report['scope'],composition=report['composition'])
    (OUT.parent/'booth_math_acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print(f'BOOTH_MATH_ACCEPTANCE_PASS lemmas={proof_count} covers={cover_count} negative={negative_count}')


if __name__=='__main__':
    main()
