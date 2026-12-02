#!/usr/bin/env python3
"""Run the randomized csr scoreboard on the CX55-mapped CSR bank.

Uses actual mapping Liberty functions at zero delay (no SDF). This checks
synthesis semantics as well as counter writes, carries and inhibit semantics.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'ip/rv32_core/eval'))
from evaluate import TT, run
OUT=ROOT/'build/rv32_core/csr_gate'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    sources=[ROOT/'ip/rv32_core/rtl/rv32_csr.sv',ROOT/'ip/rv32_core/rtl/rv32_counter64.sv']
    harness=ROOT/'ip/rv32_core/sim/csr_test.cpp'
    inputs=sources+[harness,Path(__file__).resolve(),ROOT/'ip/rv32_core/eval/evaluate.py',TT]
    hashes={str(p):sha(p) for p in inputs}
    (OUT/'synth.ys').write_text('\n'.join([
        'read_verilog -sv '+' '.join(map(str,sources)),
        'hierarchy -check -top rv32_csr','synth -top rv32_csr -flatten -noabc',
        'check -assert','select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*',
        f'dfflibmap -liberty {TT}',f'abc -liberty {TT} -D 4000','clean',
        f'read_liberty -lib -ignore_miss_func {TT}','check -assert',
        'splitnets rv32_csr','clean -purge',f'write_verilog -noattr -simple-lhs {OUT/"mapped.v"}'])+'\n')
    run(['yosys','-Q','-T','-s',OUT/'synth.ys'],OUT/'synth.log')
    run(['yosys','-Q','-T','-p',f'read_liberty -ignore_miss_func {TT}; write_verilog -noattr {OUT/"cells.v"}'],OUT/'models.log')
    run(['verilator','--cc','--exe','--build','-j','4','--assert','-Wall','--top-module','rv32_csr',
         '--Mdir',OUT/'obj','-CFLAGS','-std=c++17','-Wno-DECLFILENAME','-Wno-UNUSEDSIGNAL','-Wno-UNUSEDPARAM',
         OUT/'mapped.v',OUT/'cells.v',harness],OUT/'build.log')
    result=run([OUT/'obj/Vrv32_csr'],OUT/'test.log')
    assert 'CSR_PASS counter_cycles=253641' in result
    run(['verilator','--cc','--exe','--build','-j','4','--assert','-Wall','--top-module','rv32_csr',
         '--Mdir',OUT/'rtl_obj','-CFLAGS','-std=c++17',*sources,harness],OUT/'rtl_build.log')
    rtl_result=run([OUT/'rtl_obj/Vrv32_csr'],OUT/'rtl_test.log')
    assert result==rtl_result, 'mapped/RTL csr outcomes differ'
    assert hashes=={str(p):sha(p) for p in inputs}, 'inputs changed during regression'
    (OUT/'manifest.json').write_text(json.dumps({
        'inputs':hashes,'outputs':{p.name:sha(p) for p in
           [OUT/'mapped.v',OUT/'cells.v',OUT/'obj/Vrv32_csr',OUT/'test.log',OUT/'rtl_test.log']},
        'rtl_binary_sha256':sha(OUT/'rtl_obj/Vrv32_csr'),'rtl_gate_equal':True,
        'yosys':subprocess.check_output(['yosys','-V'],text=True).strip(),
        'verilator':subprocess.check_output(['verilator','--version'],text=True).strip(),
        'standard_cell_delays':'zero; no SDF','status':'PASS'},indent=2)+'\n')
    print(result,end='')
    print('MAPPED_CSR_PASS',flush=True)


if __name__=='__main__':main()
