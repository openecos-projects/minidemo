#!/usr/bin/env python3
"""Prove all supported CSR counter segments against an independent 64-bit counter."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import concurrent.futures,hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/rv32_core/formal_counter'
TOOLS=Path(str(formal_bin()))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    sources=[ROOT/'ip/rv32_core/rtl/rv32_counter64.sv',ROOT/'ip/rv32_core/formal/counter.sv',Path(__file__).resolve()]
    hashes={str(p):sha(p) for p in sources}
    env=dict(os.environ);env['PATH']=str(TOOLS)+':'+env['PATH']
    def run(task):
        chunk,mode=task;job=OUT/f'chunk{chunk}_{mode}.sby'
        engine='smtbmc bitwuzla' if mode=='prove' else 'btor btormc'
        depth=4 if mode=='prove' else 12
        files=' '.join(map(str,sources[:2]))
        job.write_text(f'[options]\nmode {mode}\ndepth {depth}\ntimeout 300\n\n[engines]\n{engine}\n\n[script]\n'
            +f'read -formal {files}\nchparam -set CHUNK {chunk} counter_formal\nprep -top counter_formal\n\n[files]\n'
            +'\n'.join(map(str,sources[:2]))+'\n')
        with job.with_suffix('.run.log').open('w') as log:
            result=subprocess.run(['sby','-f',str(job)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        directory=job.with_suffix('');status=(directory/'status').read_text().split()[0]
        witnesses=[];model=None
        if mode=='prove' and status=='PASS':
            log=(directory/'logfile.txt').read_text()
            assert 'returned pass for basecase' in log and 'returned pass for induction' in log
            assert 'successful proof by k-induction' in log
            model=directory/'model/design_smt2.smt2'
            assert model.read_text().count('; yosys-smt2-assert ')==64//chunk
        if mode=='cover' and status=='PASS':
            model=directory/'model/design_btor.btor'
            for witness in sorted((directory/'engine_0').glob('trace*.wit')):
                replay=subprocess.run([str(TOOLS/'btorsim'),'-c',str(model),str(witness)],text=True,capture_output=True,timeout=60)
                assert replay.returncode==0,(witness,replay.stderr)
                witnesses.append({'property':witness.read_text().splitlines()[1],'sha256':sha(witness)})
            assert {w['property'] for w in witnesses}=={f'b{i}' for i in range(5)}
        for p in sources[:2]:assert sha(directory/'src'/p.name)==hashes[str(p)]
        row={'chunk':chunk,'mode':mode,'status':status,'returncode':result.returncode,'config_sha256':sha(job),
             'model_sha256':sha(model) if model else None,'witnesses':witnesses}
        print('COUNTER_FORMAL',json.dumps(row),flush=True);return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        rows=list(pool.map(run,[(c,m) for c in [4,8,16] for m in ['prove','cover']]))
    # A broken carry must fail the reachable-state check, not just induction.
    mutant=OUT/'broken_carry.sv'
    original=sources[0].read_text();needle="{{(CHUNK-1){1'b0}},carry[part-1]}"
    assert original.count(needle)==1
    mutant.write_text(original.replace(needle,"{CHUNK{1'b0}}"))
    job=OUT/'negative.sby'
    job.write_text('[options]\nmode bmc\ndepth 12\ntimeout 60\n\n[engines]\nbtor btormc\n\n[script]\n'
        +f'read -formal {mutant} {sources[1]}\nprep -top counter_formal\n\n[files]\n{mutant}\n{sources[1]}\n')
    with job.with_suffix('.run.log').open('w') as log:
        negative=subprocess.run(['sby','-f',str(job)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
    directory=job.with_suffix('');assert (directory/'status').read_text().split()[0]=='FAIL' and negative.returncode!=0
    model=directory/'model/design_btor.btor';traces=sorted((directory/'engine_0').glob('trace*.wit'))
    assert traces
    for trace in traces:
        replay=subprocess.run([str(TOOLS/'btorsim'),'-c',str(model),str(trace)],text=True,capture_output=True,timeout=60)
        assert replay.returncode==0,replay.stderr
    assert hashes=={str(p):sha(p) for p in sources}
    (OUT/'results.json').write_text(json.dumps({'sources':hashes,'checks':rows,
        'negative_control':{'mutation':'disable all upper-segment carries','status':'FAIL_EXPECTED',
            'model_sha256':sha(model),'config_sha256':sha(job),'witnesses':{p.name:sha(p) for p in traces}}},indent=2)+'\n')
    assert all(r['status']=='PASS' and r['returncode']==0 for r in rows)


if __name__=='__main__':main()
