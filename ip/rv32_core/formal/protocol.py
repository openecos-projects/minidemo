#!/usr/bin/env python3
"""Prove multiplier/divider transaction latency, reset and backpressure."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import concurrent.futures,hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/rv32_core/formal_muldiv_protocol'


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    rtl=ROOT/'ip/rv32_core/rtl'
    sources=[rtl/(n+'.sv') for n in ['rv32_add32','rv32_add36','rv32_add64','rv32_booth_wallace','rv32_srt_step','rv32_srt4']]
    sources+=[ROOT/'ip/rv32_core/formal/muldiv_protocol.sv']
    initial={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources+[Path(__file__).resolve()]}
    env=dict(os.environ);env['PATH']=str(formal_bin()) + ':'+env['PATH']
    jobs=[]
    for divider in [0,1]:
        name='div' if divider else 'mul'
        for mode in ['prove','cover']:
            job=OUT/(name+'_'+mode+'.sby');engine='abc pdr' if mode=='prove' else 'btor btormc'
            if divider and mode=='prove':engine='smtbmc bitwuzla'
            depth=6 if divider and mode=='prove' else 55
            observe=''
            if divider:
                observe='hierarchy -top muldiv_protocol\nproc\nflatten\nwrite_json observe_before.json\ncd muldiv_protocol\n'
                for signal in ['state','iteration','abs_a','abs_b','magnitude_a','magnitude_b']:
                    observe+=f'connect -nomap -set invariants.observe_{signal} division.dut.{signal}\n'
                observe+='cd ..\nwrite_json observe_after.json\n'
            # Local datapath assertions are verified by their own math tasks;
            # this task's exact scope is the protocol assertions above.
            job.write_text(f'[options]\nmode {mode}\ndepth {depth}\ntimeout 300\n\n[engines]\n{engine}\n\n[script]\n'
                +'read -formal -D SYNTHESIS '+' '.join(map(str,sources))+f'\nchparam -set DIVIDER {divider} muldiv_protocol\n'
                +observe+'prep -top muldiv_protocol\n\n[files]\n'+'\n'.join(map(str,sources))+'\n')
            jobs.append(job)
    def run(job):
        with job.with_suffix('.run.log').open('w') as log:
            result=subprocess.run(['sby','-f',str(job)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        status=(job.with_suffix('')/'status').read_text().split()[0]
        row={'job':job.stem,'status':status,'returncode':result.returncode,'config_sha256':hashlib.sha256(job.read_bytes()).hexdigest()}
        print('MULDIV_PROTOCOL',json.dumps(row),flush=True);return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(run,jobs))
    assert initial=={name:hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in initial}
    (OUT/'results.json').write_text(json.dumps({'sources':initial,'checks':rows,
        'scope':'unbounded protocol proof; covers bounded to 55; no general arithmetic equivalence claim'},indent=2)+'\n')
    assert all(r['status']=='PASS' and r['returncode']==0 for r in rows)


if __name__=='__main__':main()
