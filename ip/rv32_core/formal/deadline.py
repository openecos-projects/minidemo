#!/usr/bin/env python3
"""Prove a bounded response deadline for every SRT transaction, without fairness."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import concurrent.futures,hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/rv32_core/formal_div_deadline'


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    sources=[ROOT/'ip/rv32_core/rtl'/(n+'.sv') for n in ['rv32_add32','rv32_add36','rv32_srt_step','rv32_srt4']]
    sources+=[ROOT/'ip/rv32_core/formal/div_deadline.sv']
    initial={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources+[Path(__file__).resolve()]}
    env=dict(os.environ);env['PATH']=str(formal_bin()) + ':'+env['PATH']
    def run(mode):
        job=OUT/(mode+'.sby');engine='abc pdr' if mode=='prove' else 'btor btormc'
        job.write_text(f'[options]\nmode {mode}\ndepth 55\ntimeout 300\n\n[engines]\n{engine}\n\n[script]\n'
            +'read -formal -D SYNTHESIS '+' '.join(map(str,sources))+'\nprep -top div_deadline\n\n[files]\n'+'\n'.join(map(str,sources))+'\n')
        with job.with_suffix('.run.log').open('w') as log:
            result=subprocess.run(['sby','-f',str(job)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        status=(job.with_suffix('')/'status').read_text().split()[0]
        row={'job':mode,'status':status,'returncode':result.returncode,'config_sha256':hashlib.sha256(job.read_bytes()).hexdigest()}
        print('DIV_DEADLINE',json.dumps(row),flush=True);return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:rows=list(pool.map(run,['prove','cover']))
    assert initial=={n:hashlib.sha256(Path(n).read_bytes()).hexdigest() for n in initial}
    (OUT/'results.json').write_text(json.dumps({'sources':initial,'checks':rows,
        'scope':'unbounded maximum 22-edge response deadline, zero-divide result, reset, backpressure; no general quotient/remainder equivalence'},indent=2)+'\n')
    assert all(r['status']=='PASS' and r['returncode']==0 for r in rows)


if __name__=='__main__':main()
