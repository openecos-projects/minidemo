#!/usr/bin/env python3
"""Prove CSR pipeline relations on the actual core and observed CSR bank."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import argparse,json,os,subprocess
from pathlib import Path
from csr_core_formal import generate
from csr_generate import ROOT,OUT as CSR,RTL,CSRS,sha,write

OUT=CSR/'pipeline_formal'
TOOLS=Path(str(formal_bin()))
PROPERTIES=Path(__file__).with_suffix('.svh')


def properties():
    template=Path(__file__).with_name('csr_check.sv.in').read_text()
    functions=template[template.index('    function automatic'):template.index('    wire csr_instruction')]
    functions=functions.replace('legalize','formal_legalize').replace('implemented','formal_implemented')
    text=functions+'''    reg [31:0] formal_read_live,formal_read_ex;
    always @*begin
        formal_read_live=0;formal_read_ex=0;
'''
    for name,addr,width in CSRS:
        for suffix,sel,dest in [('live','x_insn','live'),('ex','m_insn','ex')]:
            text+=f"        if({sel}[31:20]==12'h{addr:03x})formal_read_{dest}=csr_{suffix}_{name}[31:0];\n"
            if width==64:text+=f"        if({sel}[31:20]==12'h{addr+0x80:03x})formal_read_{dest}=csr_{suffix}_{name}[63:32];\n"
    text+='    end\n'+PROPERTIES.read_text()
    text+='    always @(posedge clk)if(formal_initialized && !reset)begin\n'
    text+='        assert(csr_read==formal_read_live);\n'
    text+='        assert(csr_illegal==(!formal_implemented(x_insn[31:20]) || (x_insn[31:30]==3 && csr_write)));\n'
    for name,addr,width in CSRS:
        if name in ['mcycle','minstret','mip']:continue
        text+=f'        if(m_valid && m_csr)assert(csr_ex_{name}==csr_live_{name});\n'
    text+='    end\n'
    return text


def prepare():
    files,macros,_=generate();OUT.mkdir(parents=True,exist_ok=True)
    original=(CSR/'rv32_core_csr_observed.sv').read_text();extra=properties()+'\n'
    observed=original.replace('endmodule',extra+'endmodule');assert observed.replace(extra,'',1)==original
    core=OUT/'rv32_core_csr_observed.sv';write(core,observed)
    wrapper=(CSR/'core_formal/rv32_csr_checked.sv').read_text()
    needle='    rv32_csr_check csr_checker(.*);';assert wrapper.count(needle)==1
    wrapper=wrapper.replace(needle,'')
    target=OUT/'rv32_csr_checked.sv';write(target,wrapper)
    top=OUT/'top.sv';text=(CSR/'core_formal/top.sv').read_text()
    # This proof has its own sole initial-reset assumption in the core.
    block='''        initialized<=1;
        if(!initialized)assume(reset);
'''
    assert text.count(block)==1;text=text.replace(block,'')
    write(top,text)
    files=[core if p.name==core.name else target if p.name==target.name else top if p.name=='top.sv' else p for p in files]
    return files,macros


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--depth',type=int,default=6);args=parser.parse_args()
    files,macros=prepare()
    config=(f'[options]\nmode prove\ndepth {args.depth}\ntimeout 180\n[engines]\nsmtbmc bitwuzla\n[script]\n'
            'read -formal -D SYNTHESIS -D ECOS_RVFI_CHECK '+' '.join(map(str,files))+
            '\nprep -top csr_core_formal\n[files]\n'+'\n'.join(map(str,[*files,macros]))+'\n')
    cfg=OUT/'prove.sby';write(cfg,config)
    env=dict(os.environ,PATH=str(TOOLS)+':'+os.environ['PATH'])
    with cfg.with_suffix('.run.log').open('w') as log:
        proc=subprocess.run(['sby','-f',cfg],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
    job=cfg.with_suffix('');status=(job/'status').read_text().split()[0]
    print('CSR_PIPELINE',status,flush=True)
    result=dict(status=status,returncode=proc.returncode,config_sha256=sha(cfg),log_sha256=sha(job/'logfile.txt'),
                sources={str(p):sha(p) for p in [*files,macros,PROPERTIES,Path(__file__)]})
    model=job/'model/design_smt2.smt2'
    if model.exists():result['model_sha256']=sha(model)
    (OUT/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    assert status=='PASS' and proc.returncode==0

if __name__=='__main__':main()
