#!/usr/bin/env python3
"""Accept the current fetch proof, original witnesses and matching RTL/gate runs."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
BASE=ROOT/'build/rv32_core'
TOOLS=Path(str(formal_bin()))


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def current(mapping):
    for name,digest in mapping.items():assert sha(Path(name))==digest,name


def replay(model,trace):
    run=subprocess.run([str(TOOLS/'btorsim'),'-c',str(model),str(trace)],text=True,capture_output=True,timeout=60)
    assert run.returncode==0,(trace,run.stderr)


def main():
    directory=BASE/'formal_fetch_order'
    report=json.loads((directory/'results.json').read_text());current(report['sources'])
    observed=directory/'rv32_fetch.sv';harness=ROOT/'ip/rv32_core/formal/fetch_order.sv'
    assert sha(observed)==report['observational_source_sha256']
    assert {r['mode'] for r in report['checks']}=={'prove','cover'}
    for row in report['checks']:
        job=directory/row['mode'];config=job.with_suffix('.sby')
        assert row['status']=='PASS' and row['returncode']==0
        assert (job/'status').read_text().split()[0]=='PASS' and sha(config)==row['config_sha256']
        for source in [observed,harness]:assert sha(job/'src'/source.name)==sha(source)
        if row['mode']=='prove':
            assert 'mode prove\n' in config.read_text()
            assert sha(job/'model/design_smt2.smt2')==row['model_sha256']
            log=(job/'logfile.txt').read_text()
            assert 'returned pass for basecase' in log and 'returned pass for induction' in log
        else:
            model=job/'model/design_btor.btor';assert sha(model)==row['model_sha256']
            traces=sorted((job/'engine_0').glob('trace*.wit'))
            assert len(traces)==len(row['witnesses'])==5
            actual=[]
            for trace in traces:
                replay(model,trace)
                actual.append({'property':trace.read_text().splitlines()[1],'sha256':sha(trace)})
            assert actual==row['witnesses']
            assert {r['property'] for r in actual}=={f'b{i}' for i in range(5)}
    negative=report['negative_control'];job=directory/'negative/discard'
    assert negative['status']=='EXPECTED_FAIL' and (job/'status').read_text().split()[0]=='FAIL'
    assert sha(job.with_suffix('.sby'))==negative['config_sha256']
    source=directory/'negative/rv32_fetch.sv'
    assert sha(source)==negative['source_sha256']==sha(job/'src/rv32_fetch.sv')
    assert sha(harness)==sha(job/'src/fetch_order.sv')
    model=job/'model/design_btor.btor';assert sha(model)==negative['model_sha256']
    assert negative['witnesses']
    for row in negative['witnesses']:
        trace=Path(row['file']);assert sha(trace)==row['sha256'];replay(model,trace)
    gate=BASE/'fetch_gate';mapping=json.loads((gate/'manifest.json').read_text())
    assert mapping['status']=='PASS' and mapping['rtl_gate_equal'];current(mapping['inputs'])
    for name,digest in mapping['outputs'].items():
        path=gate/'obj'/name if name=='Vrv32_fetch' else gate/name
        assert sha(path)==digest,name
    assert sha(gate/'rtl_obj/Vrv32_fetch')==mapping['rtl_binary_sha256']
    assert (gate/'rtl_test.log').read_bytes()==(gate/'test.log').read_bytes()
    assert (gate/'test.log').read_text().startswith('FETCH_PASS cycles=1600000 ')
    result={'status':'PASS','inductive_order_data_error_proof':True,'cover_replays':5,
            'reachable_mutant_counterexample':True,'rtl_gate_result':(gate/'test.log').read_text().strip(),
            'reports':{str(p):sha(p) for p in [directory/'results.json',gate/'manifest.json']},
            'validator_sha256':sha(Path(__file__)),
            'btorsim_sha256':sha(TOOLS.parent/'libexec/btorsim'),
            'scope':'fetch unit only; arbitrary response data/errors; legal one-outstanding bus; no fairness; zero-delay mapped cells'}
    (BASE/'fetch_acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('FETCH_ACCEPTANCE_PASS unbounded_order_data_error covers=5 negative_control=PASS RTL_GATE_EQUAL')


if __name__=='__main__':main()
