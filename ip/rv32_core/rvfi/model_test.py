#!/usr/bin/env python3
"""Check all eight arithmetic RVFI models against independent C++ integers."""
import hashlib,json,sys
from generate import ROOT,OUT,FORMAL
from models import generate_models
sys.path.insert(0,str(ROOT/'ip/rv32_core/eval'))
from evaluate import run


def main():
    models=generate_models();out=OUT/'model_test';out.mkdir(exist_ok=True)
    names=['mul','mulh','mulhsu','mulhu','div','divu','rem','remu']
    top='module model_test(input [31:0] a,b,output [31:0] value[8],output [31:0] original_div,original_rem);\n'
    for index,name in enumerate(names+['div_original','rem_original']):
        op=index if index<8 else 4 if index==8 else 6
        result=f'value[{op}]' if index<8 else 'original_div' if index==8 else 'original_rem'
        insn=0x022081b3+(op<<12)
        top+=f"rvfi_insn_{name} m{index}(.rvfi_valid(1'b1),.rvfi_insn(32'h{insn:08x}),.rvfi_pc_rdata(32'b0),.rvfi_rs1_rdata(a),.rvfi_rs2_rdata(b),.rvfi_mem_rdata(32'b0),.spec_rd_wdata({result}));\n"
    (out/'top.sv').write_text(top+'endmodule\n')
    for name in ['div','rem']:
        text=(FORMAL/f'insns/insn_{name}.v').read_text().replace(f'module rvfi_insn_{name}',f'module rvfi_insn_{name}_original')
        (out/f'{name}_original.v').write_text(text)
    sources=[out/'top.sv',out/'div_original.v',out/'rem_original.v',*[models/f'insn_{n}.v' for n in names]]
    run(['verilator','--cc','--exe','--build','-j','4','--assert','-Wall','--top-module','model_test',
         '-DRISCV_FORMAL_XLEN=32','-DRISCV_FORMAL_ILEN=32','--Mdir',out/'obj','-CFLAGS','-std=c++17',
         '-Wno-DECLFILENAME','-Wno-UNUSEDSIGNAL','-Wno-UNUSEDPARAM','-Wno-PINMISSING',
         '-Wno-WIDTHEXPAND','-Wno-WIDTHTRUNC',*sources,ROOT/'ip/rv32_core/rvfi/model_test.cpp'],out/'build.log')
    result=run([out/'obj/Vmodel_test'],out/'test.log');assert 'MODEL_PASS checks=1010832 ' in result
    inputs=sources+[ROOT/'ip/rv32_core/rvfi/model_test.cpp',ROOT/'ip/rv32_core/rvfi/models.py',models/'manifest.json']
    (out/'results.json').write_text(json.dumps({'sources':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},'result':result},indent=2)+'\n')
    print(result,end='')


if __name__=='__main__':main()
