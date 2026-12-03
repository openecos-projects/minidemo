#!/usr/bin/env python3
"""Prove the M result contract against pinned, unabstracted RVFI instruction models."""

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
import sys

ROOT = Path(__file__).resolve().parents[3]
TOOLS = Path(str(formal_bin()))
OUT = ROOT/'build/rv32_core/formal_m_isa_boundary'
CONTRACT = Path(__file__).with_name('m_isa_contract.sv')
NAMES = ['mul', 'mulh', 'mulhsu', 'mulhu', 'div', 'divu', 'rem', 'remu']
MUTATIONS = {
    'mul': ('operation==0 ? product[31:0]:product[63:32]', 'operation==0 ? product[63:32]:product[63:32]'),
    'mulh': ('wire sa=operation==1 || operation==2;', 'wire sa=operation==2;'),
    'mulhsu': ('wire sb=operation==1;', 'wire sb=operation==1 || operation==2;'),
    'mulhu': ('wire sa=operation==1 || operation==2;', 'wire sa=operation==1 || operation==2 || operation==3;'),
    'div': ('wire [31:0] signed_q=(na^nb) ? -uq:uq;', 'wire [31:0] signed_q=uq;'),
    'divu': ('wire na=!operation[0] && a[31],nb=!operation[0] && b[31];', 'wire na=a[31],nb=b[31];'),
    'rem': ('wire [31:0] signed_r=na ? -ur:ur;', 'wire [31:0] signed_r=ur;'),
    'remu': ("(operation[1] ? a:32'hffffffff)", "(operation[1] ? 32'b0:32'hffffffff)"),
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def model_directory():
    # Import the same pinned generator used by core RVFI; only two documented
    # signed-expression fixes are permitted, and ALTOPS is never defined.
    sys.path.insert(0, str(ROOT/'ip/rv32_core/rvfi'))
    from models import generate_models
    return generate_models()


def tasks():
    return [dict(name=f'{name}_{mode}',insn=name,op=op,mode=mode)
            for mode in ['prove','cover','negative'] for op,name in enumerate(NAMES)]


def instrument(task):
    name,op=task['insn'],task['op']
    body=CONTRACT.read_text()
    if task['mode']=='negative':
        before,after=MUTATIONS[name]
        assert body.count(before)==1
        body=body.replace(before,after)
    harness=f'''`define RISCV_FORMAL_XLEN 32
`define RISCV_FORMAL_ILEN 32
module boundary;
    (* anyconst *) reg [31:0] a,b,pc;
    (* anyconst *) reg [4:0] rs1,rs2,rd;
    wire [31:0] insn={{7'd1,rs2,rs1,3'd{op},rd,7'h33}};
    wire valid,trap;
    wire [4:0] spec_rs1,spec_rs2,spec_rd;
    wire [31:0] spec_result,spec_pc,spec_addr,spec_wdata,result;
    wire [3:0] spec_rm,spec_wm;
    rvfi_insn_{name} spec(.rvfi_valid(1'b1),.rvfi_insn(insn),.rvfi_pc_rdata(pc),
        .rvfi_rs1_rdata(a),.rvfi_rs2_rdata(b),.rvfi_mem_rdata(32'b0),
        .spec_valid(valid),.spec_trap(trap),.spec_rs1_addr(spec_rs1),.spec_rs2_addr(spec_rs2),.spec_rd_addr(spec_rd),
        .spec_rd_wdata(spec_result),.spec_pc_wdata(spec_pc),.spec_mem_addr(spec_addr),
        .spec_mem_rmask(spec_rm),.spec_mem_wmask(spec_wm),.spec_mem_wdata(spec_wdata));
    m_isa_contract contract(.a,.b,.operation(3'd{op}),.result);
    always @* begin
        assert(valid && !trap);
        assert(spec_rs1==rs1 && spec_rs2==rs2 && spec_rd==rd);
        assert(spec_pc==pc+4);
        assert(spec_rm==0 && spec_wm==0);
        assert(spec_result==(rd==0 ? 32'b0:result));
        cover(valid && rd!=0 && a==32'h80000000 && b==32'hffffffff);
        cover(valid && rd!=0 && a==32'hffffffff && b==0);
        cover(valid && rd==0 && a==32'h12345678 && b==32'h9abcdef0);
    end
endmodule
'''
    return {'contract.sv':body,'boundary.sv':harness}


def config(task):
    directory=OUT/(task['name']+'_input')
    files=[directory/'boundary.sv',directory/'contract.sv',
           ROOT/f"build/rv32_core/rvfi/models/insn_{task['insn']}.v"]
    mode='bmc' if task['mode']=='negative' else task['mode']
    engine='smtbmc bitwuzla' if mode=='prove' else 'btor btormc'
    return (f'[options]\nmode {mode}\ndepth 1\ntimeout 60\n[engines]\n{engine}\n'
            '[script]\nread -formal '+' '.join(map(str,files))+
            '\nprep -top boundary\n[files]\n'+'\n'.join(map(str,files))+'\n')


def run(task):
    directory=OUT/(task['name']+'_input');directory.mkdir(exist_ok=True)
    for name,body in instrument(task).items():(directory/name).write_text(body)
    cfg=OUT/(task['name']+'.sby');cfg.write_text(config(task))
    env=dict(os.environ,PATH=str(TOOLS)+':'+os.environ['PATH'])
    with cfg.with_suffix('.run.log').open('w') as log:
        proc=subprocess.run(['sby','-f',cfg],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
    job=cfg.with_suffix('');status=(job/'status').read_text().split()[0]
    model=job/'model'/('design_smt2.smt2' if task['mode']=='prove' else 'design_btor.btor')
    row=dict(task,status=status,returncode=proc.returncode,config_sha256=sha(cfg),
             model_sha256=sha(model),log_sha256=sha(job/'logfile.txt'),
             source_sha256={p.name:sha(p) for p in sorted((job/'src').glob('*.sv'))},
             spec_sha256=sha(job/'src'/f"insn_{task['insn']}.v"),
             witnesses={p.name:sha(p) for p in sorted((job/'engine_0').glob('trace*.wit'))})
    print('M_ISA_BOUNDARY',task['name'],status,flush=True)
    return row


def main():
    OUT.mkdir(parents=True,exist_ok=True);models=model_directory()
    sources=[Path(__file__).resolve(),CONTRACT,ROOT/'ip/rv32_core/rvfi/models.py',models/'manifest.json']
    sources += [models/f'insn_{n}.v' for n in NAMES]
    hashes={str(p):sha(p) for p in sources}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        rows=list(pool.map(run,tasks()))
    assert hashes=={str(p):sha(p) for p in sources}
    (OUT/'results.json').write_text(json.dumps(dict(sources=hashes,checks=rows),indent=2)+'\n')
    assert all(r['status']==('FAIL' if r['mode']=='negative' else 'PASS') and
               r['returncode']==(2 if r['mode']=='negative' else 0) for r in rows)


if __name__=='__main__':main()
