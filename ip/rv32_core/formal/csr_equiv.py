#!/usr/bin/env python3
"""Prove all CSR architectural state and outputs against the fixed reference."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import concurrent.futures,hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/rv32_core/formal_csr'
TOOLS=Path(str(formal_bin()))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    sources=[ROOT/'ip/rv32_core/rtl/rv32_csr.sv',ROOT/'ip/rv32_core/formal/csr_reference.sv',
        ROOT/'ip/rv32_core/rtl/rv32_counter64.sv',ROOT/'ip/rv32_core/formal/csr_equiv.sv',Path(__file__).resolve()]
    hashes={str(p):sha(p) for p in sources};observed=[]
    extra='    output wire [323:0] observe_state,\n'
    assignment='    assign observe_state={mstatus_mie,mstatus_mpie,mie,mtvec,mepc,mcause,mtval,mscratch,mcycle,minstret,inhibit_cycle,inhibit_instret};\n'
    for source in sources[:2]:
        text=source.read_text();boundary='    input logic clk, reset,';assert text.count(boundary)==1 and text.count('endmodule')==1
        generated=text.replace(boundary,extra+boundary).replace('endmodule',assignment+'endmodule')
        assert generated.replace(extra,'',1).replace(assignment,'',1)==text
        p=OUT/source.name;p.write_text(generated);observed.append(p)
    mutant=OUT/'bad_inhibit.sv';old='.increment(retired && !inhibit_instret)';new='.increment(retired)'
    text=observed[0].read_text();assert text.count(old)==1;mutant.write_text(text.replace(old,new))
    env=dict(os.environ);env['PATH']=str(TOOLS)+':'+env['PATH']
    def task(name):
        mode='bmc' if name=='negative' else name;depth=4 if mode=='prove' else 12
        files=[mutant if name=='negative' else observed[0],observed[1],*sources[2:4]]
        engine='smtbmc bitwuzla' if mode=='prove' else 'btor btormc'
        job=OUT/(name+'.sby');job.write_text(f'[options]\nmode {mode}\ndepth {depth}\ntimeout 300\n\n[engines]\n{engine}\n\n[script]\nread -formal '+' '.join(map(str,files))+'\nprep -top csr_equiv\n\n[files]\n'+'\n'.join(map(str,files))+'\n')
        with job.with_suffix('.run.log').open('w') as log:r=subprocess.run(['sby','-f',job],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        base=job.with_suffix('');status=(base/'status').read_text().split()[0]
        for p in files:assert sha(base/'src'/p.name)==sha(p)
        row=dict(name=name,status=status,returncode=r.returncode,config_sha256=sha(job),witnesses=[])
        expected='FAIL' if name=='negative' else 'PASS'
        if status==expected:
            if mode=='prove':
                log=(base/'logfile.txt').read_text();assert 'returned pass for basecase' in log and 'returned pass for induction' in log
                model=base/'model/design_smt2.smt2'
            else:
                model=base/'model/design_btor.btor'
                for trace in sorted((base/'engine_0').glob('trace*.wit')):
                    replay=subprocess.run([TOOLS/'btorsim','-c',model,trace],text=True,capture_output=True,timeout=60)
                    assert replay.returncode==0,replay.stderr
                    row['witnesses'].append({'file':str(trace),'property':trace.read_text().splitlines()[1],'sha256':sha(trace)})
                assert row['witnesses']
                if mode=='cover':assert {w['property'] for w in row['witnesses']}=={f'b{i}' for i in range(5)}
            row['model_sha256']=sha(model)
        print('CSR_EQUIVALENCE',json.dumps(row),flush=True);return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:rows=list(pool.map(task,['prove','cover','negative']))
    assert hashes=={str(p):sha(p) for p in sources}
    (OUT/'results.json').write_text(json.dumps(dict(sources=hashes,generated={str(p):sha(p) for p in [*observed,mutant]},checks=rows,
        scope='unbounded complete CSR architectural-state/output equivalence to fixed reference; arbitrary inputs/reset after initial reset; not independent privileged ISA certification'),indent=2)+'\n')
    assert all(r['status']==('FAIL' if r['name']=='negative' else 'PASS') and r['returncode']==(2 if r['name']=='negative' else 0) for r in rows)
if __name__=='__main__':main()
