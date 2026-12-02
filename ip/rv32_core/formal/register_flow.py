#!/usr/bin/env python3
"""Prove register dataflow and the unchanged stock RVFI register checker."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/rv32_core/formal_register_flow'
RTL=ROOT/'ip/rv32_core/rtl'
RVFI=ROOT/'ip/rv32_core/rvfi'
BASE=ROOT/'build/rv32_core/rvfi_formal/checks'
ORIGINAL=ROOT/'build/rv32_core/rvfi_formal/cores/ecos/checks/reg_ch0.sby'
CHECKED=ROOT/'build/rv32_core/rvfi/rv32_checked.sv'
TOOLS=Path(str(formal_bin()))
PROPERTIES=Path(__file__).with_suffix('.svh')
CUT='wrapper.u_core.u_core.x_result'
BINDINGS=[('wrapper.u_core.u_core.formal_index','checker_inst.register_index'),
    ('formal_index','checker_inst.register_index'),
    ('formal_known','wrapper.u_core.u_core.formal_known'),
    ('formal_value','wrapper.u_core.u_core.formal_value'),
    ('formal_shadow','checker_inst.register_shadow'),
    ('formal_written','checker_inst.register_written'),
    ('formal_insn_order','checker_inst.insn_order')]
BRIDGE='''
    wire formal_known,formal_written;
    wire [4:0] formal_index;
    wire [31:0] formal_value,formal_shadow;
    wire [63:0] formal_insn_order;
    always @(posedge clock)begin
        if(!reset && cycle<=24)begin
            assert(rvfi_order<=cycle);
            if(cycle>=10 && formal_written && rvfi_order<=formal_insn_order)begin
                assert(formal_known);assert(formal_value==formal_shadow);
            end
        end
        cover(cycle==24 && rvfi_valid && !rvfi_trap && formal_written &&
              formal_index!=0 && formal_index==rvfi_rs1_addr && rvfi_rs1_rdata!=0);
        cover(cycle==24 && rvfi_valid && !rvfi_trap && formal_written &&
              formal_index!=0 && formal_index==rvfi_rs2_addr && rvfi_rs2_rdata!=0);
    end
'''
TOP='''`define RISCV_FORMAL
`define RISCV_FORMAL_NRET 1
`define RISCV_FORMAL_XLEN 32
`define RISCV_FORMAL_ILEN 32
`define RISCV_FORMAL_ALIGNED_MEM
`define RISCV_FORMAL_MEM_FAULT
`include "rvfi_macros.vh"
module register_top(input clock);
    (* anyseq *) reg reset;
    `RVFI_WIRES
    rvfi_wrapper wrapper(.clock,.reset,`RVFI_CONN);
endmodule
'''
MUTATIONS={
    'negative_wb':('rv32_core.sv','if (x_wb_hit1) x_src1=w_result;','if (x_wb_hit1) x_src1=x_r1;'),
    'negative_mem':('rv32_core.sv','if (x_mem_hit2) x_src2=m_result;','if (x_mem_hit2) x_src2=w_result;'),
    'negative_stall':('rv32_core.sv','x_r1<=x_src1; x_r2<=x_src2;','x_r1<=x_r1; x_r2<=x_src2;'),
    'negative_rf':('rv32_regfile.sv','regs[write_addr] <= write_data;',"regs[write_addr] <= write_data ^ 32'b1;"),
}


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def inputs():
    return [*sorted(RTL.glob('*.sv')),RVFI/'rv32_rvfi.sv',RVFI/'formal_wrapper.sv',CHECKED,
        *[BASE/n for n in ['rvfi_macros.vh','rvfi_channel.sv','rvfi_testbench.sv','rvfi_reg_check.sv']],
        ORIGINAL,PROPERTIES,Path(__file__).resolve()]


def tasks():
    return [dict(name='dataflow',stock=False,mode='prove',depth=8,engine='smtbmc bitwuzla'),
        dict(name='stock',stock=True,mode='prove',depth=8,engine='smtbmc bitwuzla'),
        dict(name='covers',stock=False,mode='cover',depth=32,engine='btor btormc'),
        dict(name='stock_covers',stock=True,mode='cover',depth=25,engine='btor btormc')]+[
        dict(name=name,stock=False,mode='bmc',depth=28,engine='btor btormc') for name in MUTATIONS]


def instrument(task):
    originals={n:(RTL/n).read_text() for n in ['rv32_core.sv','rv32_regfile.sv']}
    if task['name'] in MUTATIONS:
        name,before,after=MUTATIONS[task['name']];assert originals[name].count(before)==1
        originals[name]=originals[name].replace(before,after)
    core=originals['rv32_core.sv'];rf=originals['rv32_regfile.sv']
    decl='wire [4:0] formal_index;' if task['stock'] else '(* anyconst *) reg [4:0] formal_index;'
    extra=f"    localparam FORMAL_STOCK={int(task['stock'])};\n"+PROPERTIES.read_text().replace('FORMAL_INDEX_DECL',decl)+'\n'
    ports='\n        .formal_index(formal_index),.formal_value(formal_rf),'
    assert core.count('    rv32_regfile regfile (')==core.count('endmodule')==1
    observed=core.replace('    rv32_regfile regfile (','    rv32_regfile regfile ('+ports).replace('endmodule',extra+'endmodule')
    assert observed.replace(ports,'',1).replace(extra,'',1)==core
    rf_ports='    input logic [4:0] formal_index,\n    output wire [31:0] formal_value,\n'
    rf_value="    assign formal_value=formal_index==0 ? 32'b0 : regs[formal_index];\n"
    assert rf.count('    input logic clk,')==rf.count('endmodule')==1
    observed_rf=rf.replace('    input logic clk,',rf_ports+'    input logic clk,').replace('endmodule',rf_value+'endmodule')
    assert observed_rf.replace(rf_ports,'',1).replace(rf_value,'',1)==rf
    files={'rv32_core.sv':observed,'rv32_regfile.sv':observed_rf}
    if task['stock']:
        tb=(BASE/'rvfi_testbench.sv').read_text();files['rvfi_testbench.sv']=tb.replace('endmodule',BRIDGE+'endmodule',1)
        assert files['rvfi_testbench.sv'].replace(BRIDGE,'',1)==tb
    else:files['top.sv']=TOP
    return files


def config(task):
    directory=OUT/(task['name']+'_input');top='rvfi_testbench' if task['stock'] else 'register_top'
    core_files=[directory/p.name if p.name in ['rv32_core.sv','rv32_regfile.sv'] else p for p in sorted(RTL.glob('*.sv'))]
    core_files += [RVFI/'rv32_rvfi.sv',CHECKED,RVFI/'formal_wrapper.sv']
    if task['stock']:
        original=ORIGINAL.read_text()
        inline='[file defines.sv]'+original.split('[file defines.sv]',1)[1]
        assert '`define RISCV_FORMAL_CHECK_CYCLE 24\n' in inline
        read='reg_ch0.sv';files=[BASE/n for n in ['rvfi_macros.vh','rvfi_channel.sv','rvfi_reg_check.sv']]
        files+=[directory/'rvfi_testbench.sv']
        connect='hierarchy -top rvfi_testbench\nproc\nflatten\nwrite_json observe_before.json\ncd rvfi_testbench\n'
        connect+=''.join(f'connect -nomap -set {dest} {source}\n' for dest,source in BINDINGS)
        connect+='cd ..\nwrite_json observe_after.json\n'
    else:
        inline='';read=str(directory/'top.sv');files=[BASE/'rvfi_macros.vh',directory/'top.sv'];connect=''
    files+=core_files
    return (f"[options]\nmode {task['mode']}\ndepth {task['depth']}\ntimeout 300\n\n[engines]\n{task['engine']}\n\n[script]\n"
        +'read -formal -D SYNTHESIS '+read+' '+' '.join(map(str,core_files))+'\n'+connect+
        f'prep -flatten -nordff -top {top}\nchformal -early\nwrite_json original.json\n'
        +f'select -assert-count 1 {top}/w:{CUT}\ncutpoint {top}/w:{CUT}\nwrite_json abstract.json\n'
        +'\n[files]\n'+'\n'.join(map(str,files))+'\n\n'+inline)


def main():
    OUT.mkdir(parents=True,exist_ok=True);initial={str(p):sha(p) for p in inputs()}
    env=dict(os.environ);env['PATH']=str(TOOLS)+':'+env['PATH']
    def run(task):
        directory=OUT/(task['name']+'_input');directory.mkdir(exist_ok=True)
        for name,text in instrument(task).items():(directory/name).write_text(text)
        cfg=OUT/(task['name']+'.sby');cfg.write_text(config(task));base=cfg.with_suffix('')
        with cfg.with_suffix('.run.log').open('w') as log:
            run=subprocess.run(['sby','-f',cfg],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        row=dict(task,status=(base/'status').read_text().split()[0],returncode=run.returncode,
            config_sha256=sha(cfg),log_sha256=sha(base/'logfile.txt'))
        row['sources']={str(p):sha(p) for p in directory.glob('*.sv')}
        model=base/'model'/('design_smt2.smt2' if task['mode']=='prove' else 'design_btor.btor')
        if model.exists():row['model_sha256']=sha(model)
        row['witnesses']={p.name:sha(p) for p in sorted((base/'engine_0').glob('trace*.wit'))}
        row['netlists']={p.name:sha(p) for p in sorted((base/'src').glob('*.json'))}
        print('REGISTER_FLOW',task['name'],row['status'],flush=True);return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(run,tasks()))
    assert initial=={str(p):sha(p) for p in inputs()}
    (OUT/'results.json').write_text(json.dumps(dict(sources=initial,checks=rows),indent=2)+'\n')
    assert all(r['status']==('FAIL' if r['name'] in MUTATIONS else 'PASS') for r in rows)


if __name__=='__main__':main()
