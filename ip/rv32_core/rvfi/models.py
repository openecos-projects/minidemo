#!/usr/bin/env python3
"""Stage pinned RVFI models, with two explicit signed-expression fixes.

SV propagates an unsigned ternary arm into a context-sized / or % expression.
A separate signed wire makes the arithmetic independent of the guard's type.
The original checkout remains unchanged. Every derived file records its hash.
"""
import hashlib,json,subprocess
from generate import ROOT,OUT,FORMAL,REVISION


def generate_models():
    assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=FORMAL,text=True).strip()==REVISION
    subprocess.run(['git','diff','--exit-code','HEAD'],cwd=FORMAL,check=True,stdout=subprocess.DEVNULL)
    models=OUT/'models';models.mkdir(parents=True,exist_ok=True)
    source=FORMAL/'insns'
    names=['isa_rv32imc.v','isa_rv32imc.txt']+[f'insn_{n}.v' for n in (source/'isa_rv32imc.txt').read_text().split()]
    records={}
    for name in names:
        text=(source/name).read_text();original=text
        if name in ['insn_div.v','insn_rem.v']:
            op='/' if name=='insn_div.v' else '%'
            expression=f'$signed(rvfi_rs1_rdata) {op} $signed(rvfi_rs2_rdata)'
            assert text.count(expression)==1
            text=text.replace(expression,'signed_arithmetic')
            marker='`else\n  wire [`RISCV_FORMAL_XLEN-1:0] result ='
            assert text.count(marker)==1
            text=text.replace(marker, f'`else\n  wire signed [`RISCV_FORMAL_XLEN-1:0] signed_arithmetic = {expression};\n  wire [`RISCV_FORMAL_XLEN-1:0] result =')
        target=models/name
        if not target.exists() or target.read_text()!=text:target.write_text(text)
        records[name]={'upstream_sha256':hashlib.sha256(original.encode()).hexdigest(),
                       'derived_sha256':hashlib.sha256(text.encode()).hexdigest(),'modified':text!=original}
    target=models/'manifest.json';text=json.dumps({'revision':REVISION,'files':records},indent=2)+'\n'
    if not target.exists() or target.read_text()!=text:target.write_text(text)
    return models


if __name__=='__main__':generate_models()
