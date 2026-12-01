#!/usr/bin/env python3
"""Run all ACT4 self-checking tests on CX55-mapped CPU, including trace ports.

Preserving trace permits the identical retirement/protocol checks as RTL. The
standard-cell models come from actual mapping Liberty, with zero delays/no SDF.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'ip/rv32_core/eval'))
from evaluate import TT, run
OUT=ROOT/'build/rv32_core/arch_gate'


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    sources=sorted((ROOT/'ip/rv32_core/rtl').glob('*.sv'))
    hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    (OUT/'synth.ys').write_text('\n'.join([
        'read_verilog -sv '+' '.join(map(str,sources)),
        'chparam -set RESET_PC 2147483648 rv32_core',
        'hierarchy -check -top rv32_core','synth -top rv32_core -flatten -noabc',
        'check -assert','select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*',
        f'dfflibmap -liberty {TT}',f'abc -liberty {TT} -D 4000','clean',
        f'read_liberty -lib -ignore_miss_func {TT}','check -assert',
        'splitnets rv32_core','clean -purge',f'write_verilog -noattr -simple-lhs {OUT/"core.v"}'])+'\n')
    run(['yosys','-Q','-T','-s',OUT/'synth.ys'],OUT/'synth.log')
    assert hashes=={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    run(['yosys','-Q','-T','-p',f'read_liberty -ignore_miss_func {TT}; write_verilog -noattr {OUT/"cells.v"}'],OUT/'models.log')
    subprocess.run([sys.executable,str(ROOT/'ip/rv32_core/sim/build_manifest.py'),'capture','arch_gate'],check=True,cwd=ROOT)
    run(['verilator','--cc','--exe','--build','-j','4','--assert','-Wall','--top-module','rv32_core',
         '--Mdir',OUT,'-CFLAGS','-std=c++17','-Wno-DECLFILENAME','-Wno-UNUSEDSIGNAL','-Wno-UNUSEDPARAM',
         OUT/'core.v',OUT/'cells.v',ROOT/'ip/rv32_core/sim/arch_test.cpp'],OUT/'build.log')
    assert hashes=={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    subprocess.run([sys.executable,str(ROOT/'ip/rv32_core/sim/build_manifest.py'),'finish','arch_gate'],check=True,cwd=ROOT)
    subprocess.run([sys.executable,str(ROOT/'ip/rv32_core/sim/run_arch.py'),'--profile','arch_gate'],check=True,cwd=ROOT)
    (OUT/'synth_manifest.json').write_text(json.dumps({'sources':hashes,
        'liberty':str(TT),'liberty_sha256':hashlib.sha256(TT.read_bytes()).hexdigest(),
        'standard_cell_delays':'zero; no SDF'},indent=2)+'\n')
    print('MAPPED_CORE_ACT4_PASS tests=160',flush=True)


if __name__=='__main__':main()
