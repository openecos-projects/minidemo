#!/usr/bin/env python3
"""Bounded full-core CSR checking; retain timeouts explicitly, replay covers."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
from csr_generate import ROOT,OUT,RTL,CSRS,generate_csr,sha,write

BASE=OUT/'core_formal'
TOOLS=Path(str(formal_bin()))


def generate():
    files=list(generate_csr());BASE.mkdir(parents=True,exist_ok=True)
    # The dedicated task keeps the CSR monitor; stock integer instruction
    # assertions have their own independent RVFI tasks and remain unchanged.
    wrapper=(OUT/'rv32_csr_checked.sv').read_text()
    needle='    rv32_rvfi_check rvfi_checker(.*);'
    assert wrapper.count(needle)==1
    observed=BASE/'rv32_csr_checked.sv';write(observed,wrapper.replace(needle,''))
    files=[observed if p.name==observed.name else p for p in files]
    files+=[p for p in sorted(RTL.glob('*.sv')) if p.stem not in ['rv32_core','rv32_csr']]
    files+=[ROOT/'ip/rv32_core/rvfi/rv32_rvfi.sv']
    bus=ROOT/'ip/rv32_core/rvfi/formal_wrapper.sv'
    wrapper=bus.read_text();assert wrapper.count('rv32_checked #')==1
    adapted=BASE/'formal_wrapper.sv';write(adapted,wrapper.replace('rv32_checked #','rv32_csr_checked #'))
    files+=[adapted]
    macros=ROOT/'build/tools-src/riscv-formal/checks/rvfi_macros.vh'
    text='''`define RISCV_FORMAL_NRET 1
`define RISCV_FORMAL_XLEN 32
`define RISCV_FORMAL_ILEN 32
`define RISCV_FORMAL_ALIGNED_MEM
`define RISCV_FORMAL_MEM_FAULT
'''+''.join('`define RISCV_FORMAL_CSR_'+name.upper()+'\n' for name,_,_ in CSRS)
    text+=f'`include "{macros}"\n'
    text+='''module csr_core_formal(input clock);
    reg initialized=0;
    (* anyseq *) reg reset;
    `RVFI_WIRES
    rvfi_wrapper dut(.clock,.reset,`RVFI_CONN);
    always @(posedge clock)begin
        initialized<=1;
        if(!initialized)assume(reset);
        cover(rvfi_valid && rvfi_insn[6:0]==7'h73 && rvfi_insn[13:12]!=0 && !rvfi_trap);
        cover(rvfi_valid && rvfi_insn==32'h30200073 && !rvfi_trap);
        cover(rvfi_valid && rvfi_trap && rvfi_insn[6:0]==7'h73);
    end
endmodule
'''
    top=BASE/'top.sv';write(top,text);files=[top]+files
    sources=[*files,macros,bus,Path(__file__).resolve(),Path(__file__).with_name('csr_generate.py'),
        Path(__file__).with_name('csr_check.sv.in'),RTL/'rv32_core.sv',RTL/'rv32_csr.sv',
        ROOT/'ip/rv32_core/rvfi/generate.py',OUT/'rv32_csr_checked.sv']
    return files,macros,{str(p):sha(p) for p in sources}


def configuration(name,files,macros):
    mode='bmc' if name=='assertions' else 'cover'
    engine='btor btormc --checkall' if mode=='bmc' else 'btor btormc'
    return (f'[options]\nmode {mode}\ndepth 24\ntimeout 240\n\n[engines]\n{engine}\n\n[script]\n'
        +'read -formal -D ECOS_RVFI_CHECK '+' '.join(map(str,files))+'\nprep -top csr_core_formal\n\n[files]\n'
        +'\n'.join(map(str,[*files,macros]))+'\n')


def main():
    files,macros,initial=generate()
    env=dict(os.environ);env['PATH']=str(TOOLS)+':'+env['PATH']
    def run(name):
        job=BASE/(name+'.sby');write(job,configuration(name,files,macros))
        with job.with_suffix('.run.log').open('w') as log:
            process=subprocess.run(['sby','-f',job],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        base=job.with_suffix('');status=(base/'status').read_text().split()[0]
        row=dict(name=name,status=status,returncode=process.returncode,config_sha256=sha(job),
            log_sha256=sha(base/'logfile.txt'))
        for p in [*files,macros]:assert sha(p)==sha(base/'src'/p.name)
        model=base/'model/design_btor.btor'
        if model.exists():row['model_sha256']=sha(model)
        if name=='covers' and status=='PASS':
            witnesses=sorted((base/'engine_0').glob('trace*.wit'))
            assert len(witnesses)==3
            for witness in witnesses:
                replay=subprocess.run([TOOLS/'btorsim','-c',model,witness],capture_output=True,text=True,timeout=60)
                assert replay.returncode==0,(witness,replay.stderr)
            assert {p.read_text().splitlines()[1] for p in witnesses}=={'b0','b1','b2'}
            row['witnesses']={p.name:sha(p) for p in witnesses}
        print('CSR_CORE_FORMAL',name,status,flush=True)
        return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:checks=list(pool.map(run,['assertions','covers']))
    assert initial=={p:sha(Path(p)) for p in initial}
    report=dict(sources=initial,checks=checks,scope='24-cycle bounded CSR retirement checks on the full actual core; '
        'arbitrary instruction/data, faults, IRQ, reset and bus delays; no operand or instruction restrictions')
    write(BASE/'results.json',json.dumps(report,indent=2)+'\n')
    assert all(row['status'] in ['PASS','TIMEOUT'] for row in checks),checks
    assert all(row['returncode']==0 for row in checks if row['status']=='PASS')


if __name__=='__main__':main()
