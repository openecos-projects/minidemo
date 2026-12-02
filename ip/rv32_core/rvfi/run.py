#!/usr/bin/env python3
"""Run unchanged Spike and ACT4 harnesses with independent RVFI assertions."""
import argparse
import subprocess
import sys
from generate import ROOT,OUT,FORMAL,REVISION,generate
from models import generate_models
sys.path.insert(0,str(ROOT/'ip/rv32_core/eval'))
from evaluate import run


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',choices=['core_rvfi','arch_rvfi','all'],default='all')
    args=parser.parse_args()
    assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=FORMAL,text=True).strip()==REVISION
    subprocess.run(['git','diff','--exit-code','HEAD'],cwd=FORMAL,check=True,stdout=subprocess.DEVNULL)
    wrapper=generate()
    models=generate_models()
    sources=sorted((ROOT/'ip/rv32_core/rtl').glob('*.sv'))
    sources += [ROOT/'ip/rv32_core/rvfi/rv32_rvfi.sv',ROOT/'ip/rv32_core/rvfi/rv32_rvfi_check.sv',wrapper,models/'isa_rv32imc.v']
    sources += [models/f'insn_{n}.v' for n in (models/'isa_rv32imc.txt').read_text().split()]
    for profile in (['core_rvfi','arch_rvfi'] if args.profile=='all' else [args.profile]):
        out=ROOT/'build/rv32_core'/profile;out.mkdir(parents=True,exist_ok=True)
        manifest=ROOT/'ip/rv32_core/sim/build_manifest.py'
        subprocess.run([sys.executable,str(manifest),'capture',profile],cwd=ROOT,check=True)
        flags='-std=c++20 -I'+str(OUT/'include');libs=''
        if profile=='core_rvfi':
            sb=ROOT/'build/spike-build';ss=ROOT/'build/tools-src/spike'
            flags+=' '+' '.join('-iquote '+str(p) for p in [sb,*[ss/n for n in ['riscv','fesvr','softfloat']]])
            libs='-Wl,--start-group '+' '.join(str(sb/f'lib{n}.a') for n in ['riscv','disasm','softfloat','fesvr','fdt'])+' -Wl,--end-group -lpthread -ldl'
        cmd=['verilator','--cc','--exe','--build','-j','4','--assert','-Wall','--top-module','rv32_checked',
             '-GRESET_PC=2147483648','-DECOS_RVFI_CHECK','-DRISCV_FORMAL_XLEN=32','-DRISCV_FORMAL_ILEN=32',
             '-DRISCV_FORMAL_ALIGNED_MEM','-DRISCV_FORMAL_COMPRESSED','-Wno-DECLFILENAME','-Wno-UNUSEDSIGNAL','-Wno-UNUSEDPARAM',
             ROOT/'ip/rv32_core/rvfi/vendor.vlt','-MAKEFLAGS','CXX=/usr/bin/g++ LINK=/usr/bin/g++',
             '--Mdir',out,'-o','Vrv32_core','-CFLAGS',flags]
        if libs:cmd+=['-LDFLAGS',libs]
        harness='core_test.cpp' if profile=='core_rvfi' else 'arch_test.cpp'
        cmd += [*sources,ROOT/'ip/rv32_core/sim'/harness]
        run(cmd,out/'build.log')
        subprocess.run([sys.executable,str(manifest),'finish',profile],cwd=ROOT,check=True)
        runner='run.py' if profile=='core_rvfi' else 'run_arch.py'
        subprocess.run([sys.executable,str(ROOT/'ip/rv32_core/sim'/runner),'--profile',profile],cwd=ROOT,check=True)
        print('RVFI_SIMULATION_PASS',profile,flush=True)


if __name__=='__main__':main()
