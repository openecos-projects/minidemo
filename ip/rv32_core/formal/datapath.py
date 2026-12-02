#!/usr/bin/env python3
"""Prove the actual adders and SRT recurrence, with replayed negative controls."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import concurrent.futures,hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/rv32_core/formal_datapath'
TOOLS=Path(str(formal_bin()))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    rtl=ROOT/'ip/rv32_core/rtl';formal=ROOT/'ip/rv32_core/formal'
    sources=[rtl/f'rv32_add{w}.sv' for w in [32,36,64]]+[rtl/'rv32_srt_step.sv']
    sources += [formal/f'add{w}_formal.sv' for w in [32,36,64]]+[formal/'srt_step_formal.sv',Path(__file__).resolve()]
    hashes={str(p):sha(p) for p in sources}
    # Covers add observations only; every original assertion and assumption remains.
    original=(formal/'srt_step_formal.sv').read_text()
    extra='    always @* begin\n'+''.join(f'        cover(digit=={d});\n' for d in [-2,-1,0,1,2])+'    end\n'
    assert original.count('endmodule')==1
    observed=OUT/'srt_covers.sv';observed.write_text(original.replace('endmodule',extra+'endmodule'))
    assert observed.read_text().replace(extra,'',1)==original
    original=(rtl/'rv32_add32.sv').read_text();needle='assign c[0]=cin;'
    assert original.count(needle)==1
    mutant=OUT/'bad_carry.sv';mutant.write_text(original.replace(needle,"assign c[0]=1'b0;"))
    tasks=[(f'add{w}','prove',[rtl/f'rv32_add{w}.sv',formal/f'add{w}_formal.sv'],f'add{w}_formal','smtbmc bitwuzla',1) for w in [32,36,64]]
    tasks += [('srt','prove',[rtl/'rv32_add36.sv',rtl/'rv32_srt_step.sv',formal/'srt_step_formal.sv'],'srt_step_formal','smtbmc z3',1),
              ('srt_cover','cover',[rtl/'rv32_add36.sv',rtl/'rv32_srt_step.sv',observed],'srt_step_formal','btor btormc',1),
              ('negative','bmc',[mutant,formal/'add32_formal.sv'],'add32_formal','btor btormc',1)]
    env=dict(os.environ);env['PATH']=str(TOOLS)+':'+env['PATH']
    def run(task):
        name,mode,files,top,engine,depth=task;job=OUT/(name+'.sby')
        job.write_text(f'[options]\nmode {mode}\ndepth {depth}\ntimeout 300\n\n[engines]\n{engine}\n\n[script]\nread -formal '
            +' '.join(map(str,files))+f'\nprep -top {top}\n\n[files]\n'+'\n'.join(map(str,files))+'\n')
        with job.with_suffix('.run.log').open('w') as log:r=subprocess.run(['sby','-f',job],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        base=job.with_suffix('');status=(base/'status').read_text().split()[0]
        row=dict(name=name,status=status,returncode=r.returncode,config_sha256=sha(job),files={str(p):sha(p) for p in files})
        expected='FAIL' if name=='negative' else 'PASS'
        if status==expected:
            if mode=='prove':
                log=(base/'logfile.txt').read_text();assert 'returned pass for basecase' in log and 'returned pass for induction' in log
                row['model_sha256']=sha(base/'model/design_smt2.smt2')
            else:
                model=base/'model/design_btor.btor';traces=sorted((base/'engine_0').glob('trace*.wit'))
                assert len(traces)==(1 if name=='negative' else 5)
                for trace in traces:
                    replay=subprocess.run([TOOLS/'btorsim','-c',model,trace],text=True,capture_output=True,timeout=60)
                    assert replay.returncode==0,(trace,replay.stderr)
                row['model_sha256']=sha(model);row['witnesses']={p.name:sha(p) for p in traces}
                if name=='srt_cover':assert {p.read_text().splitlines()[1] for p in traces}=={f'b{i}' for i in range(5)}
        for p in files:assert sha(p)==sha(base/'src'/p.name),p
        print('DATAPATH',name,status,flush=True);return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:rows=list(pool.map(run,tasks))
    assert hashes=={str(p):sha(p) for p in sources}
    record=dict(sources=hashes,generated={str(p):sha(p) for p in [observed,mutant]},checks=rows,
        scope='All-input 32/36/64-bit addition; SRT digit/remainder recurrence under normalized-divisor and remainder-range assumptions; not full multiplier/divider result proof')
    (OUT/'results.json').write_text(json.dumps(record,indent=2)+'\n')
    assert all(r['status']==('FAIL' if r['name']=='negative' else 'PASS') and r['returncode']==(2 if r['name']=='negative' else 0) for r in rows)
if __name__=='__main__':main()
