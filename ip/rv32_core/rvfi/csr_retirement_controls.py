#!/usr/bin/env python3
"""Exercise original CSR monitor covers and replay actual-RTL error witnesses."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import concurrent.futures,json,os,subprocess
from pathlib import Path
from csr_core_formal import generate
from csr_generate import ROOT,OUT as CSR,sha,write

OUT=CSR/'retirement_controls'
TOOLS=Path(str(formal_bin()))
MUTATIONS={
    'negative_sample':('rv32_core_csr_observed.sv',
        'csr_pre_mcycle<=csr_select_mcycle ? csr_ex_mcycle : csr_live_mcycle;',
        'csr_pre_mcycle<=csr_live_mcycle;'),
    'negative_warl':('rv32_csr_observed.sv',"12'h304: mie<=write_data & 32'h888;","12'h304: mie<=write_data & 32'h889;"),
    'negative_return':('rv32_core_csr_observed.sv',
        '.return_enter(m_fire && m_mret && !m_exception)',".return_enter(1'b0)"),
    'negative_trap_value':('rv32_core_csr_observed.sv',
        ".trap_value(irq_fire ? 32'b0 : m_final_tval)",".trap_value(32'b0)"),
}


def covers():
    body='''    reg formal_saw_csr=0,formal_reset_after_csr=0;
    always @(posedge clk)begin
        if(reset && formal_saw_csr)formal_reset_after_csr<=1;
        if(!reset && trace_valid && !trace_interrupt && !trace_trap && trace_insn[6:0]==7'h73 && trace_insn[13:12]!=0)formal_saw_csr<=1;
        if(!reset)begin
'''
    for form in [1,2,3,5,6,7]:
        body+=f"            cover(trace_valid && !trace_interrupt && !trace_trap && trace_insn[6:0]==7'h73 && trace_insn[14:12]==3'd{form});\n"
    for name in ['mcycle','minstret']:
        for bit in [0,63]:body+=f'            cover(trace_valid && !trace_interrupt && rvfi_csr_{name}_wmask[{bit}]);\n'
    body+="""            cover(trace_valid && !trace_interrupt && !trace_trap && trace_insn==32'h30200073);
            cover(trace_valid && !trace_interrupt && trace_trap && trace_insn[6:0]==7'h73 && trace_cause==2);
            cover(trace_valid && trace_interrupt);
            cover(formal_reset_after_csr && trace_valid && !trace_interrupt && !trace_trap && trace_insn[6:0]==7'h73 && trace_insn[13:12]!=0);
        end
    end
"""
    return body


def prepared(name,base_files):
    folder=OUT/(name+'_input');folder.mkdir(parents=True,exist_ok=True);files=[]
    for p in base_files:
        text=p.read_text()
        changed=False
        if name in MUTATIONS and p.name==MUTATIONS[name][0]:
            _,old,new=MUTATIONS[name];assert text.count(old)==1;text=text.replace(old,new);changed=True
        if name=='covers' and p.name=='rv32_core_csr_observed.sv':
            text=text.replace('endmodule',covers()+'endmodule');changed=True
        if p.name=='top.sv':
            text='\n'.join(l for l in text.splitlines() if 'cover(' not in l)+'\n';changed=True
        if changed:target=folder/p.name;write(target,text);files.append(target)
        else:files.append(p)
    return files


def configuration(name,files,macros):
    mode='cover' if name=='covers' else 'bmc'
    depth=40 if name=='covers' else 24
    return (f'[options]\nmode {mode}\ndepth {depth}\ntimeout 180\n[engines]\nbtor btormc\n[script]\n'
        'read -formal -D SYNTHESIS -D ECOS_RVFI_CHECK '+' '.join(map(str,files))+
        '\nprep -top csr_core_formal\n[files]\n'+'\n'.join(map(str,[*files,macros]))+'\n')


def main():
    files,macros,original=generate();OUT.mkdir(parents=True,exist_ok=True)
    initial={**original,str(Path(__file__)):sha(Path(__file__))}
    env=dict(os.environ,PATH=str(TOOLS)+':'+os.environ['PATH'])
    def run(name):
        sources=prepared(name,files);cfg=OUT/(name+'.sby');write(cfg,configuration(name,sources,macros))
        with cfg.with_suffix('.run.log').open('w') as log:
            proc=subprocess.run(['sby','-f',cfg],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        job=cfg.with_suffix('');status=(job/'status').read_text().split()[0]
        expected='PASS' if name=='covers' else 'FAIL'
        row=dict(name=name,status=status,returncode=proc.returncode,config_sha256=sha(cfg),
                 log_sha256=sha(job/'logfile.txt'),sources={str(p):sha(p) for p in [*sources,macros]})
        model=job/'model/design_btor.btor'
        if model.exists():row['model_sha256']=sha(model)
        traces=sorted((job/'engine_0').glob('trace*.wit'));row['witnesses']={p.name:sha(p) for p in traces}
        if status==expected:
            assert proc.returncode==(0 if name=='covers' else 2)
            assert len(traces)==(14 if name=='covers' else 1),(name,len(traces))
            for wit in traces:
                replay=subprocess.run([TOOLS/'btorsim','-c',model,wit],capture_output=True,text=True,timeout=60)
                assert replay.returncode==0,(wit,replay.stderr)
            if name=='covers':assert {p.read_text().splitlines()[1] for p in traces}=={f'b{k}' for k in range(14)}
        print('CSR_RETIREMENT_CONTROL',name,status,flush=True)
        return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:rows=list(pool.map(run,['covers',*MUTATIONS]))
    assert initial=={n:sha(Path(n)) for n in initial}
    (OUT/'results.json').write_text(json.dumps(dict(sources=initial,checks=rows),indent=2)+'\n')
    assert all(r['status']==('PASS' if r['name']=='covers' else 'FAIL') for r in rows)

if __name__=='__main__':main()
