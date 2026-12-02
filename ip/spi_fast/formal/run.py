#!/usr/bin/env python3
"""Prove unused MISO samples cannot affect the actual controller or its pins."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import concurrent.futures,hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/spi_fast/sampling';TOOLS=Path(str(formal_bin()))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    rtl=ROOT/'ip/spi_fast/rtl/spi_flash.v';harness=ROOT/'ip/spi_fast/formal/sampling.sv'
    sources=[rtl,harness,Path(__file__).resolve()];snapshot={str(p):sha(p) for p in sources}
    original=rtl.read_text();extra='    output wire [112:0] observe_shared,\n    output wire observe_use,observe_raw,observe_fall,\n'
    connections='''    assign observe_shared={command_shift,next_addr,bit_count,break_count,state,reset_pipe,
        phase,response_valid,stream_valid,cs_active,miso_sample_valid,receive_shift};
    assign observe_use=!reset_active && ((state==READ_DATA && !phase && miso_sample_valid) || state==RESPOND);
    assign observe_raw=miso_sample;
    assign observe_fall=spi_clk && (reset_active || !((state==SEND_COMMAND || state==SEND_DUMMY || state==READ_DATA) && phase));
'''
    boundary='    input  logic                         pclk,';assert original.count(boundary)==1 and original.count('endmodule')==1
    observed=OUT/'spi_flash.v';text=original.replace(boundary,extra+boundary).replace('endmodule',connections+'endmodule');observed.write_text(text)
    assert text.replace(extra,'',1).replace(connections,'',1)==original
    mutant=OUT/'mutant.v';old='if (!phase && miso_sample_valid)';new='if (phase && miso_sample_valid)';assert text.count(old)==1
    mutant.write_text(text.replace(old,new))
    env=dict(os.environ);env['PATH']=str(TOOLS)+':'+env['PATH']
    def task(name):
        mode='bmc' if name=='negative' else name;source=mutant if name=='negative' else observed
        depth=20 if mode=='prove' else 400
        engine='smtbmc bitwuzla' if mode=='prove' else 'btor btormc'
        job=OUT/(name+'.sby');job.write_text(f'[options]\nmode {mode}\nmulticlock on\ndepth {depth}\ntimeout 300\n\n[engines]\n{engine}\n\n[script]\nread -formal {source} {harness}\nprep -top sampling\n\n[files]\n{source}\n{harness}\n')
        with job.with_suffix('.run.log').open('w') as log:run=subprocess.run(['sby','-f',str(job)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        directory=job.with_suffix('');status=(directory/'status').read_text().split()[0]
        for p in [source,harness]:assert sha(p)==sha(directory/'src'/p.name)
        row={'name':name,'status':status,'returncode':run.returncode,'config_sha256':sha(job),'witnesses':[]}
        if mode=='prove' and status=='PASS':
            log=(directory/'logfile.txt').read_text();assert 'returned pass for basecase' in log and 'returned pass for induction' in log
            row['model_sha256']=sha(directory/'model/design_smt2.smt2')
        if mode!='prove' and status==('FAIL' if name=='negative' else 'PASS'):
            model=directory/'model/design_btor.btor';row['model_sha256']=sha(model)
            for path in sorted((directory/'engine_0').glob('trace*.wit')):
                run_=subprocess.run([TOOLS/'btorsim','-c',model,path],text=True,capture_output=True,timeout=60)
                assert run_.returncode==0,run_.stderr
                row['witnesses'].append({'file':str(path),'sha256':sha(path),'property':path.read_text().splitlines()[1]})
            assert row['witnesses']
            if mode=='cover':assert {r['property'] for r in row['witnesses']}=={'b0','b1'}
        print('SAMPLING_FORMAL',json.dumps(row),flush=True);return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:rows=list(pool.map(task,['prove','cover','negative']))
    assert snapshot=={str(p):sha(p) for p in sources}
    (OUT/'results.json').write_text(json.dumps({'sources':snapshot,'observed_sha256':sha(observed),'mutant_sha256':sha(mutant),'checks':rows,
        'scope':'unbounded noninterference of unused MISO capture edges and consumed-edge separation >=2 SYS; arbitrary controls/reset/data, initial reset only; not analog metastability or full serial-data proof'},indent=2)+'\n')
    assert all(r['status']==('FAIL' if r['name']=='negative' else 'PASS') and r['returncode']==(2 if r['name']=='negative' else 0) for r in rows)


if __name__=='__main__':main()
