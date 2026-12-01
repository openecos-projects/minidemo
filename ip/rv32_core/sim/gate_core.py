#!/usr/bin/env python3
"""Apply the complete Spike/protocol/trap/IRQ regression to the mapped CPU.

First run arch-gate-test, which produces and validates the same mapped CPU.
"""
import subprocess
import sys
from pathlib import Path
from build_manifest import validate

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'ip/rv32_core/eval'))
from evaluate import run
OUT=ROOT/'build/rv32_core/core_gate'


def main():
    mapped=validate('arch_gate')
    OUT.mkdir(parents=True,exist_ok=True)
    spike_build=ROOT/'build/spike-build';spike_src=ROOT/'build/tools-src/spike'
    includes=' '.join('-iquote '+str(p) for p in [spike_build,*[spike_src/n for n in ['riscv','fesvr','softfloat']]])
    libraries='-Wl,--start-group '+' '.join(str(spike_build/f'lib{n}.a') for n in
                  ['riscv','disasm','softfloat','fesvr','fdt'])+' -Wl,--end-group -lpthread -ldl'
    manifest=ROOT/'ip/rv32_core/sim/build_manifest.py'
    subprocess.run([sys.executable,str(manifest),'capture','core_gate'],cwd=ROOT,check=True)
    run(['verilator','--cc','--exe','--build','-j','4','--assert','-Wall','--top-module','rv32_core',
         '-MAKEFLAGS','CXX=/usr/bin/g++ LINK=/usr/bin/g++','--Mdir',OUT,
         '-CFLAGS','-std=c++20 '+includes,'-LDFLAGS',libraries,
         '-Wno-DECLFILENAME','-Wno-UNUSEDSIGNAL','-Wno-UNUSEDPARAM',
         ROOT/'build/rv32_core/arch_gate/core.v',ROOT/'build/rv32_core/arch_gate/cells.v',
         ROOT/'ip/rv32_core/sim/core_test.cpp'],OUT/'build.log')
    subprocess.run([sys.executable,str(manifest),'finish','core_gate'],cwd=ROOT,check=True)
    subprocess.run([sys.executable,str(ROOT/'ip/rv32_core/sim/programs.py')],cwd=ROOT,check=True)
    subprocess.run([sys.executable,str(ROOT/'ip/rv32_core/sim/run.py'),'--profile','core_gate'],cwd=ROOT,check=True)
    assert mapped==validate('arch_gate')
    print('MAPPED_CORE_SPIKE_PASS tests=100',flush=True)


if __name__=='__main__':main()
