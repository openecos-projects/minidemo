#!/usr/bin/env python3
"""Prove fetch ordering/data/errors with observational RTL ports only."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import concurrent.futures,hashlib,json,os,re,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/rv32_core/formal_fetch_order'
TOOLS=Path(str(formal_bin()))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def negative_control(observed,harness,depth,env):
    directory=OUT/'negative';directory.mkdir(exist_ok=True)
    source=directory/'rv32_fetch.sv'
    old='wire push = receive && !pending_killed;'
    new='wire push = receive;'
    original=observed.read_text();assert original.count(old)==1
    source.write_text(original.replace(old,new))
    assert source.read_text().replace(new,old,1)==original
    job=directory/'discard.sby'
    job.write_text('[options]\nmode bmc\ndepth 12\ntimeout 300\n\n[engines]\nbtor btormc --checkall\n\n[script]\n'
        +f'read -formal {source} {harness}\nchparam -set DEPTH {depth} fetch_order\nprep -top fetch_order\n\n[files]\n{source}\n{harness}\n')
    with job.with_suffix('.run.log').open('w') as log:
        run=subprocess.run(['sby','-f',str(job)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
    result=job.with_suffix('');status=(result/'status').read_text().split()[0]
    assert status=='FAIL' and run.returncode==2, 'negative control must find a reachable violation'
    for p in [source,harness]:assert sha(result/'src'/p.name)==sha(p)
    model=result/'model/design_btor.btor';traces=sorted((result/'engine_0').glob('trace*.wit'))
    assert traces
    witnesses=[]
    for trace in traces:
        replay=subprocess.run([str(TOOLS/'btorsim'),'-c',str(model),str(trace)],capture_output=True,text=True,timeout=60)
        assert replay.returncode==0,replay.stderr
        witnesses.append({'file':str(trace),'sha256':sha(trace)})
    return {'status':'EXPECTED_FAIL','mutation':'enqueue a response killed by redirect',
            'config_sha256':sha(job),'source_sha256':sha(source),'model_sha256':sha(model),'witnesses':witnesses}


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    rtl=ROOT/'ip/rv32_core/rtl/rv32_fetch.sv';harness=ROOT/'ip/rv32_core/formal/fetch_order.sv'
    sources=[rtl,harness,Path(__file__).resolve()];hashes={str(p):sha(p) for p in sources}
    original=rtl.read_text();depth=int(re.search(r'queue_pc\s*\[(\d+)\]',original)[1]);assert depth in [2,3]
    extra=f'''
    output wire [1:0] observe_count,
    output wire [2:0] observe_head,observe_tail,
    output wire observe_pending,observe_pending_killed,observe_held,observe_held_killed,
    output wire [31:0] observe_pending_pc,observe_held_pc,observe_next_pc,
    output wire [{depth*32-1}:0] observe_queue_pc,observe_queue_data,
    output wire [{depth-1}:0] observe_queue_error,
'''
    boundary='    input logic clk, reset,';assert original.count(boundary)==1 and original.count('endmodule')==1
    connections=''
    for name in ['count','pending','pending_killed','held','held_killed','pending_pc','held_pc','next_pc']:
        connections+=f'    assign observe_{name}={name};\n'
    connections+='    assign observe_head=head;\n    assign observe_tail=tail;\n'
    # Normalize the physical ring into logical queue order for the independent
    # four-entry reference FIFO. This only adds observation ports and wires.
    for name in ['queue_pc','queue_data','queue_error']:
        words=[]
        for offset in reversed(range(depth)):
            words.append(f'(head[0] ? {name}[{offset}] : head[1] ? {name}[{(offset+1)%depth}] : {name}[{(offset+2)%depth}])')
        connections+=f'    assign observe_{name}={{'+','.join(words)+'};\n'
    observed=OUT/'rv32_fetch.sv'
    observed.write_text(original.replace(boundary,extra+boundary).replace('endmodule',connections+'endmodule'))
    # Removing the exact added declarations/continuous observations must
    # recover the original source byte for byte; no RTL behavior is replaced.
    assert observed.read_text().replace(extra,'',1).replace(connections,'',1)==original
    env=dict(os.environ);env['PATH']=str(TOOLS)+':'+env['PATH']
    def run(mode):
        job=OUT/(mode+'.sby');engine='smtbmc bitwuzla' if mode=='prove' else 'btor btormc'
        steps=6 if mode=='prove' else 28
        job.write_text(f'[options]\nmode {mode}\ndepth {steps}\ntimeout 300\n\n[engines]\n{engine}\n\n[script]\n'
            +f'read -formal {observed} {harness}\nchparam -set DEPTH {depth} fetch_order\nprep -top fetch_order\n\n[files]\n{observed}\n{harness}\n')
        with job.with_suffix('.run.log').open('w') as log:
            result=subprocess.run(['sby','-f',str(job)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        directory=job.with_suffix('');status=(directory/'status').read_text().split()[0];model=None;witnesses=[]
        for p in [observed,harness]:assert sha(directory/'src'/p.name)==sha(p)
        if status=='PASS':
            if mode=='prove':
                log=(directory/'logfile.txt').read_text()
                assert 'returned pass for basecase' in log and 'returned pass for induction' in log
                model=directory/'model/design_smt2.smt2'
            else:
                model=directory/'model/design_btor.btor'
                for trace in sorted((directory/'engine_0').glob('trace*.wit')):
                    replay=subprocess.run([str(TOOLS/'btorsim'),'-c',str(model),str(trace)],capture_output=True,text=True,timeout=60)
                    assert replay.returncode==0,replay.stderr
                    witnesses.append({'property':trace.read_text().splitlines()[1],'sha256':sha(trace)})
                assert {w['property'] for w in witnesses}=={f'b{i}' for i in range(5)}
        row={'mode':mode,'status':status,'returncode':result.returncode,'config_sha256':sha(job),'model_sha256':sha(model) if model else None,'witnesses':witnesses}
        print('FETCH_ORDER',json.dumps(row),flush=True);return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:rows=list(pool.map(run,['prove','cover']))
    negative=negative_control(observed,harness,depth,env)
    assert hashes=={str(p):sha(p) for p in sources}
    (OUT/'results.json').write_text(json.dumps({'sources':hashes,'depth':depth,'observational_source_sha256':sha(observed),'checks':rows,
        'negative_control':negative,
        'scope':'unbounded PC ordering, arbitrary per-response data/errors, handshake stability and reset/redirect; no response fairness assumption'},indent=2)+'\n')
    assert all(r['status']=='PASS' and r['returncode']==0 for r in rows)


if __name__=='__main__':main()
