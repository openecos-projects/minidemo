#!/usr/bin/env python3
"""Run the complete arithmetic scoreboard on the CX55-mapped M extension.

Uses actual mapping Liberty functions at zero delay (no SDF). This checks
synthesis semantics as well as arithmetic and handshake behavior.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'ip/rv32_core/eval'))
from evaluate import TT, run
OUT=ROOT/'build/rv32_core/muldiv_gate'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    sources=[ROOT/'ip/rv32_core/rtl'/f'{name}.sv' for name in
             ['rv32_muldiv','rv32_booth_wallace','rv32_srt4','rv32_srt_step',
              'rv32_add32','rv32_add36','rv32_add64']]
    harness=ROOT/'ip/rv32_core/sim/muldiv_test.cpp'
    inputs=sources+[harness,Path(__file__).resolve(),ROOT/'ip/rv32_core/eval/evaluate.py',TT]
    hashes={str(p):sha(p) for p in inputs}
    (OUT/'synth.ys').write_text('\n'.join([
        'read_verilog -sv '+' '.join(map(str,sources)),
        'hierarchy -check -top rv32_muldiv','synth -top rv32_muldiv -flatten -noabc',
        'check -assert','select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*',
        f'dfflibmap -liberty {TT}',f'abc -liberty {TT} -D 4000','clean',
        f'read_liberty -lib -ignore_miss_func {TT}','check -assert',
        'splitnets rv32_muldiv','clean -purge',f'write_verilog -noattr -simple-lhs {OUT/"mapped.v"}'])+'\n')
    run(['yosys','-Q','-T','-s',OUT/'synth.ys'],OUT/'synth.log')
    run(['yosys','-Q','-T','-p',f'read_liberty -ignore_miss_func {TT}; write_verilog -noattr {OUT/"cells.v"}'],OUT/'models.log')
    run(['verilator','--cc','--exe','--build','-j','4','--assert','-Wall','--top-module','rv32_muldiv',
         '--Mdir',OUT/'obj','-CFLAGS','-std=c++17','-Wno-DECLFILENAME','-Wno-UNUSEDSIGNAL','-Wno-UNUSEDPARAM',
         OUT/'mapped.v',OUT/'cells.v',harness],OUT/'build.log')
    result=run([OUT/'obj/Vrv32_muldiv'],OUT/'test.log')
    assert 'MULDIV_PASS transactions=810820 reset_aborts=797' in result
    assert hashes=={str(p):sha(p) for p in inputs}, 'inputs changed during regression'
    (OUT/'manifest.json').write_text(json.dumps({
        'inputs':hashes,'outputs':{p.name:sha(p) for p in
           [OUT/'mapped.v',OUT/'cells.v',OUT/'obj/Vrv32_muldiv',OUT/'test.log']},
        'yosys':subprocess.check_output(['yosys','-V'],text=True).strip(),
        'verilator':subprocess.check_output(['verilator','--version'],text=True).strip(),
        'standard_cell_delays':'zero; no SDF','status':'PASS'},indent=2)+'\n')
    print(result,end='')
    print('MAPPED_MULDIV_PASS',flush=True)


if __name__=='__main__':main()
