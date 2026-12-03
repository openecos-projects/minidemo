#!/usr/bin/env python3
"""Check the original RVFI checker consumes the discharged M tuple contracts."""
import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
from m_isa_boundary import ROOT,TOOLS,CONTRACT,NAMES,sha

OUT=ROOT/'build/rv32_core/formal_m_stock_boundary'
BASE=ROOT/'build/rv32_core/rvfi_formal/checks'
MODELS=ROOT/'build/rv32_core/rvfi/models'


def instrument(k,negative=False):
    return f'''`define RISCV_FORMAL_NRET 1
`define RISCV_FORMAL_XLEN 32
`define RISCV_FORMAL_ILEN 32
`define RISCV_FORMAL_CHANNEL_IDX 0
`define RISCV_FORMAL_ALIGNED_MEM
`define RISCV_FORMAL_MEM_FAULT
`define RISCV_FORMAL_COMPRESSED
`define RISCV_FORMAL_INSN_MODEL rvfi_insn_{NAMES[k]}
`include "rvfi_macros.vh"
module stock_boundary(input clock);
    (* anyconst *) reg [31:0] a,b,pc;
    (* anyconst *) reg [4:0] rs1,rs2,rd;
    `RVFI_WIRES
    wire [31:0] value;
    assign rvfi_valid=1;
    assign rvfi_order=0;
    assign rvfi_insn={{7'd1,rs2,rs1,3'd{k},rd,7'h33}};
    assign rvfi_trap=0;assign rvfi_halt=0;assign rvfi_intr=0;
    assign rvfi_mode=3;assign rvfi_ixl=1;
    assign rvfi_rs1_addr=rs1;assign rvfi_rs2_addr=rs2;assign rvfi_rd_addr=rd;
    assign rvfi_rs1_rdata=rs1==0 ? 32'b0:a;
    assign rvfi_rs2_rdata=rs2==0 ? 32'b0:b;
    m_isa_contract contract(.a(rvfi_rs1_rdata),.b(rvfi_rs2_rdata),.operation(3'd{k}),.result(value));
    assign rvfi_rd_wdata=(rd==0 ? 32'b0:value){" ^ 32'b1" if negative else ''};
    assign rvfi_pc_rdata=pc;assign rvfi_pc_wdata=pc+4;
    assign rvfi_mem_rmask=0;assign rvfi_mem_wmask=0;
    // Arbitrary unused fields ensure the tuple contract is not stronger than
    // the actual core theorem where masks are zero.
    (* anyconst *) reg [31:0] unused_addr,unused_rdata,unused_wdata;
    (* anyconst *) reg [3:0] unused_fault_rmask,unused_fault_wmask;
    assign rvfi_mem_addr=unused_addr;assign rvfi_mem_rdata=unused_rdata;assign rvfi_mem_wdata=unused_wdata;
    assign rvfi_mem_fault=0;
    assign rvfi_mem_fault_rmask=unused_fault_rmask;assign rvfi_mem_fault_wmask=unused_fault_wmask;
    rvfi_insn_check stock_check(.clock,.reset(1'b0),.check(1'b1),`RVFI_CONN);
endmodule
'''


def tasks():return [(n,k,False) for k,n in enumerate(NAMES)]+[('negative_result',0,True)]


def node(name):return f'(|stock_boundary_n {name}| s)'


def conditions():
    from srt_transaction import eq,bv,both,neg,ite,op
    # These are precisely the five independent m_isa_boundary theorems,
    # instantiated at the actual spec inputs (their identity is checked below).
    fields=[node('stock_check.spec_valid'),neg(node('stock_check.spec_trap')),
        *[eq(node('stock_check.spec_'+x+'_addr'),node(y)) for x,y in [('rs1','rs1'),('rs2','rs2'),('rd','rd')]],
        eq(node('stock_check.spec_pc_wdata'),op('bvadd',node('pc'),bv(4,32))),
        eq(node('stock_check.spec_mem_rmask'),bv(0,4)),eq(node('stock_check.spec_mem_wmask'),bv(0,4))]
    result=eq(node('stock_check.spec_rd_wdata'),ite(eq(node('rd'),bv(0,5)),bv(0,32),node('value')))
    inputs=[eq(node('stock_check.rs1_rdata_or_zero'),node('rvfi_rs1_rdata')),
            eq(node('stock_check.rs2_rdata_or_zero'),node('rvfi_rs2_rdata')),
            eq(node('contract.a'),node('rvfi_rs1_rdata')),eq(node('contract.b'),node('rvfi_rs2_rdata'))]
    return fields,result,inputs


def query(model,kind):
    from srt_transaction import both
    fields,result,inputs=conditions()
    text='(set-option :timeout 60000)\n'+model+'\n(declare-fun s () |stock_boundary_s|)\n(assert (|stock_boundary_h| s))\n'
    text+='(assert '+both(fields)+')\n'
    if kind=='inputs':text+='(assert (not '+both(inputs)+'))\n'
    else:
        text+='(assert '+result+')\n'
        if kind!='premise':text+='(assert (not (|stock_boundary_a| s)))\n'
    return text+'(check-sat)\n'


def run(task):
    name,k,negative=task
    source=OUT/(name+'.sv');source.write_text(instrument(k,negative))
    model=OUT/(name+'.smt2');script=OUT/(name+'.ys')
    # The checker and arithmetic specification are copied verbatim as inputs.
    # No cut, removed assertion, or replacement spec is permitted.
    files=[source,CONTRACT,MODELS/f'insn_{NAMES[k]}.v',BASE/'rvfi_insn_check.sv']
    script.write_text('read -formal -I '+str(BASE)+' '+' '.join(map(str,files))+
        '\nprep -top stock_boundary -flatten\nopt -full\nchformal -lower\nwrite_smt2 -wires '+str(model)+'\n')
    proc=subprocess.run([TOOLS/'yosys','-Q','-T','-q','-s',script],capture_output=True,text=True,timeout=60)
    assert proc.returncode==0 and not proc.stderr,(name,proc.stdout,proc.stderr)
    text=model.read_text()
    assertions=[l for l in text.splitlines() if l.startswith('; yosys-smt2-assert ')]
    assumptions=[l for l in text.splitlines() if l.startswith('; yosys-smt2-assume ')]
    assert assertions and all('rvfi_insn_check.sv:' in l for l in assertions)
    assert len(assumptions)==1 and 'rvfi_insn_check.sv:' in assumptions[0]
    checks=[]
    for kind in ['inputs','consumer','premise']:
        cfg=OUT/(name+'_'+kind+'.smt2');cfg.write_text(query(text,kind))
        run=subprocess.run([TOOLS/'z3',cfg],capture_output=True,text=True,timeout=75)
        expected='sat' if kind=='premise' or (negative and kind=='consumer') else 'unsat'
        log=cfg.with_suffix('.log');log.write_text(run.stdout+run.stderr)
        assert run.returncode==0 and run.stdout.strip()==expected and not run.stderr,(name,kind,run.stdout,run.stderr)
        checks.append(dict(kind=kind,status=expected,query_sha256=sha(cfg),log_sha256=sha(log)))
    print('M_STOCK_BOUNDARY',name,'PASS' if not negative else 'REJECTED_BAD_RESULT',flush=True)
    return dict(name=name,status='PASS' if not negative else 'NEGATIVE_REJECTED',assertions=len(assertions),
                sources={str(p):sha(p) for p in files},script_sha256=sha(script),model_sha256=sha(model),checks=checks)


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    inputs=[Path(__file__),CONTRACT,BASE/'rvfi_insn_check.sv',BASE/'rvfi_macros.vh',*[MODELS/f'insn_{n}.v' for n in NAMES]]
    initial={str(p):sha(p) for p in inputs}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(run,tasks()))
    assert initial=={str(p):sha(p) for p in inputs}
    result=dict(status='PASS_STOCK_CHECKER_BOUNDARY',sources=initial,checks=rows,
        contract='The actual retirement tuple and the independently proved spec tuple imply every unchanged stock RVFI instruction-checker assertion, including x0 and memory-fault handling. Unused masked fields are arbitrary.',
        premises='The five m_isa_boundary theorems for the reference spec outputs; separate exact SMT checks establish that the spec and contract see identical zero-corrected operands. These are discharged component theorems, not additional restrictions on CPU inputs.',
        full_core_m_closed=False)
    (OUT/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print('M_STOCK_BOUNDARY_PASS consumers=8 negatives=1')

if __name__=='__main__':main()
