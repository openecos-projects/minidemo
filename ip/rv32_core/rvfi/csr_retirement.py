#!/usr/bin/env python3
"""Prove the complete unchanged CSR retirement monitor with state invariants."""
import argparse,json,os,subprocess
from pathlib import Path
from csr_pipeline import prepare,properties,TOOLS
from csr_generate import ROOT,OUT as CSR,CSRS,sha,write

OUT=CSR/'retirement_formal'
CORE='dut.u_core.u_core'
CHECKER='dut.u_core.csr_checker'


def bindings():return [(CORE+'.formal_shadow_'+n,CHECKER+'.formal_observe_shadow_'+n) for n,_,_ in CSRS]


def history():
    text='\n'+''.join(f'    wire [63:0] formal_shadow_{name};\n' for name,_,_ in CSRS)
    text+='    always @(posedge clk)if(formal_initialized && !reset)begin\n'
    for name,addr,width in CSRS:
        if name in ['mcycle','minstret','mip']:continue
        live=f"{{32'b0,csr_live_{name}}}" if width==32 else f'csr_live_{name}'
        old=f'formal_shadow_{name}'
        irq={'mstatus':f"({old}&~64'h88)|(({old}&8)<<4)",
             'mepc':"{32'b0,trace_pc&32'hfffffffe}",
             'mcause':"{32'b0,trace_cause}",'mtval':"64'b0"}.get(name,old)
        pre=f"{{32'b0,csr_pre_{name}}}" if width==32 else f'csr_pre_{name}'
        post=f"{{32'b0,rvfi_csr_{name}_wdata}}" if width==32 else f'rvfi_csr_{name}_wdata'
        text+=f'''        if(!trace_valid)assert({live}=={old});
        else if(trace_interrupt)assert({live}==({irq}));
        else begin assert({pre}=={old});assert({live}=={post});end
'''
    text+='    end\n'
    return text


def prepare_retirement():
    files,macros=prepare();OUT.mkdir(parents=True,exist_ok=True)
    source=next(p for p in files if p.name=='rv32_core_csr_observed.sv').read_text()
    extra=history();core=OUT/'rv32_core_csr_observed.sv'
    augmented=source.replace('endmodule',extra+'endmodule');assert augmented.replace(extra,'',1)==source
    write(core,augmented)
    checker=(CSR/'rv32_csr_check.sv').read_text()
    observe='\n'+''.join(f'    wire [63:0] formal_observe_shadow_{name}=shadow[{i}];\n' for i,(name,_,_) in enumerate(CSRS))
    augmented=checker.replace('endmodule',observe+'endmodule');assert augmented.replace(observe,'',1)==checker
    monitor=OUT/'rv32_csr_check.sv';write(monitor,augmented)
    wrapper=OUT/'rv32_csr_checked.sv';write(wrapper,(CSR/'core_formal/rv32_csr_checked.sv').read_text())
    files=[core if p.name==core.name else monitor if p.name==monitor.name else wrapper if p.name==wrapper.name else p for p in files]
    return files,macros


def config(files,macros,depth):
    script='read -formal -D SYNTHESIS -D ECOS_RVFI_CHECK '+' '.join(map(str,files))+'\nhierarchy -top csr_core_formal\nproc\nflatten\n'
    script+='write_json observe_before.json\ncd csr_core_formal\n'
    script+=''.join(f'connect -nomap -set {dst} {src}\n' for dst,src in bindings())
    script+='cd ..\nwrite_json observe_after.json\nprep -top csr_core_formal\n'
    # Elaboration takes about three minutes; induction itself takes about 80 s.
    # Budget includes both, so the source-to-proof run can finish reproducibly.
    return f'[options]\nmode prove\ndepth {depth}\ntimeout 600\n[engines]\nsmtbmc bitwuzla\n[script]\n'+script+'\n[files]\n'+'\n'.join(map(str,[*files,macros]))+'\n'


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--depth',type=int,default=6);args=parser.parse_args()
    files,macros=prepare_retirement();cfg=OUT/'prove.sby';write(cfg,config(files,macros,args.depth))
    env=dict(os.environ,PATH=str(TOOLS)+':'+os.environ['PATH'])
    with cfg.with_suffix('.run.log').open('w') as log:
        proc=subprocess.run(['sby','-f',cfg],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
    job=cfg.with_suffix('');status=(job/'status').read_text().split()[0]
    print('CSR_RETIREMENT',status,flush=True)
    result=dict(status=status,returncode=proc.returncode,config_sha256=sha(cfg),log_sha256=sha(job/'logfile.txt'),
                sources={str(p):sha(p) for p in [*files,macros,Path(__file__),Path(__file__).with_name('csr_pipeline.py'),Path(__file__).with_name('csr_pipeline.svh')]})
    model=job/'model/design_smt2.smt2'
    if model.exists():result['model_sha256']=sha(model)
    (OUT/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    assert status=='PASS' and proc.returncode==0

if __name__=='__main__':main()
