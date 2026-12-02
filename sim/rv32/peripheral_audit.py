#!/usr/bin/env python3
"""Accept current peripheral proofs and matching RTL/CX55 counter regressions."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[2] / "tools"))
from project_env import formal_bin

import hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'build/rv32_soc'
BTORSIM=Path(str(formal_bin() / 'btorsim'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def sources(mapping):
    for name,digest in mapping.items():assert sha(Path(name) if Path(name).is_absolute() else ROOT/name)==digest,name
def replay(model,trace):
    result=subprocess.run([str(BTORSIM),'-c',str(model),str(trace)],text=True,capture_output=True,timeout=60)
    assert result.returncode==0,(trace,result.stderr)


def main():
    reports={};witness_count=0;proof_count=0
    for directory in ['timer_formal','peripheral_formal']:
        base=OUT/directory;report=json.loads((base/'results.json').read_text());sources(report['sources'])
        if 'generated' in report:sources(report['generated'])
        for row in report['checks']:
            assert row['status']=='PASS' and row['returncode']==0,row
            name=f'chunk{row["chunk"]}_{row["mode"]}' if 'chunk' in row else row['mode']
            job=base/name;assert (job/'status').read_text().split()[0]=='PASS'
            config=base/(name+'.sby');assert sha(config)==row['config_sha256']
            if row['mode']=='prove':
                assert 'mode prove\n' in config.read_text()
                log=(job/'logfile.txt').read_text()
                assert 'returned pass for basecase' in log and 'returned pass for induction' in log
                assert sha(job/'model/design_smt2.smt2')==row['model_sha256'];proof_count+=1
            else:
                model=job/'model/design_btor.btor';assert sha(model)==row['model_sha256']
                traces=sorted((job/'engine_0').glob('trace*.wit'))
                expected=5 if directory=='timer_formal' else 4
                assert len(traces)==len(row['witnesses'])==expected
                hashes={w['sha256'] for w in row['witnesses']};properties=set()
                for trace in traces:
                    assert sha(trace) in hashes;replay(model,trace);witness_count+=1
                    properties.add(trace.read_text().splitlines()[1])
                assert properties=={f'b{i}' for i in range(expected)}
        if directory=='timer_formal':
            negative=report['negative_control'];job=base/'negative'
            assert negative['status']=='FAIL_EXPECTED' and (job/'status').read_text().split()[0]=='FAIL'
            assert sha(base/'negative.sby')==negative['config_sha256']
            model=job/'model/design_btor.btor';assert sha(model)==negative['model_sha256']
            assert negative['witnesses']
            for name,digest in negative['witnesses'].items():
                trace=job/'engine_0'/name;assert sha(trace)==digest;replay(model,trace)
        reports[directory]=sha(base/'results.json')
    simulations=[]
    for directory in ['timer_test','timer_gate']:
        base=OUT/directory;report=json.loads((base/'results.json').read_text())
        sources(report['sources']);sources(report['models'])
        assert sha(base/'obj/Vrv32_peripherals')==report['binary_sha256']
        assert (base/'test.log').read_text().strip()==report['result']
        assert report['gate']==(directory=='timer_gate')
        assert report['result'].startswith('TIMER_BUS_PASS ')
        simulations.append(report['result']);reports[directory]=sha(base/'results.json')
    assert simulations[0]==simulations[1]
    assert proof_count==4 and witness_count==19
    (OUT/'peripheral_acceptance.json').write_text(json.dumps({'status':'PASS','reports':reports,
        'inductive_proofs':proof_count,'cover_replays':witness_count,'negative_control':'replayed reachable carry-error counterexample',
        'rtl_gate_result':simulations[0],'validator_sha256':sha(Path(__file__)),
        'btorsim_sha256':sha(BTORSIM.parent.parent/'libexec/btorsim')},indent=2)+'\n')
    print('PERIPHERAL_ACCEPTANCE_PASS proofs=4 covers=19 RTL_GATE_EQUAL negative_control=PASS')


if __name__=='__main__':main()
