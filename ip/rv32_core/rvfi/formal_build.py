#!/usr/bin/env python3
"""Generate stock riscv-formal checks in build/, without editing vendor files."""
from pathlib import Path
import hashlib,json,subprocess,sys
from generate import ROOT,FORMAL,REVISION,generate
from models import generate_models


def main():
    assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=FORMAL,text=True).strip()==REVISION
    base=ROOT/'build/rv32_core/rvfi_formal'
    work=base/'cores/ecos';work.mkdir(parents=True,exist_ok=True)
    models=generate_models()
    for name,target in [('checks',FORMAL/'checks'),('insns',models)]:
        p=base/name
        if p.is_symlink() and p.resolve()!=target.resolve():p.unlink()
        if not p.exists():p.symlink_to(target,target_is_directory=True)
    wrapper=generate()
    sources=sorted((ROOT/'ip/rv32_core/rtl').glob('*.sv'))+[ROOT/'ip/rv32_core/rvfi/rv32_rvfi.sv',
              wrapper,ROOT/'ip/rv32_core/rvfi/formal_wrapper.sv']
    cfg='''[options]
isa rv32imc
nbus 2
solver btormc
mode bmc

[depth]
insn 20
insn_(mul|mulh|mulhsu|mulhu) 24
insn_(div|divu|rem|remu) 44
reg 10 24
pc_fwd 10 24
pc_bwd 10 24
unique 1 10 24
causal 10 24
bus_imem 1 24
bus_imem_fault 1 24
bus_dmem 1 24
bus_dmem_fault 1 24

[defines]
`define RISCV_FORMAL_ALIGNED_MEM
`define RISCV_FORMAL_MEM_FAULT

[verilog-files]
'''+ '\n'.join(map(str,sources))+'\n'
    (work/'checks.cfg').write_text(cfg)
    subprocess.run([sys.executable,str(FORMAL/'checks/genchecks.py')],cwd=work,check=True)
    for p in (work/'checks').glob('*.sby'):
        text=p.read_text().replace('expect pass,fail','expect pass').replace('[options]','[options]\ntimeout 300')
        # ABC bmc3 checks all earlier cycles too; its SBY engine has no skip.
        text='\n'.join(s for s in text.splitlines() if not s.startswith('skip '))+'\n'
        p.write_text(text)
        if p.name.startswith('insn_'):
            cover=text.replace('mode bmc','mode cover')
            cover='\n'.join(s for s in cover.splitlines() if not s.startswith('skip '))+'\n'
            p.with_name('cover_'+p.name).write_text(cover)
    inputs=sources+[Path(__file__).resolve(),ROOT/'ip/rv32_core/rvfi/generate.py',ROOT/'ip/rv32_core/rvfi/models.py']
    inputs+=list(models.glob('*'))+list((FORMAL/'checks').glob('*.sv'))+[FORMAL/'checks/rvfi_macros.vh',FORMAL/'checks/genchecks.py']
    (base/'inputs.json').write_text(json.dumps({'riscv_formal_revision':REVISION,
       'sources':{str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
       'assumptions':'reset initially; legal native bus handshake only; arbitrary data, faults, interrupts and backpressure',
       'arithmetic':'actual Booth-Wallace and SRT RTL; no ALTOPS substitution',
       'scope':'bounded instruction and consistency checks; no full-core induction claim'},indent=2)+'\n')
    print('RVFI_FORMAL_GENERATED',work/'checks')


if __name__=='__main__':main()
