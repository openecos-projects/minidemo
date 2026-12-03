#!/usr/bin/env python3
"""Functional mapped-netlist regression with original timed CX55 SRAM models.

Standard cells use Boolean/sequential models generated from the same Liberty as
synthesis. This does not annotate cell/interconnect SDF delays or replace STA.
"""
import hashlib
import argparse
import concurrent.futures
import json
import subprocess
from soc_synth import ROOT, OUT, TT, MEM, NAME, execute


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--build-only',action='store_true')
    mode.add_argument('--test-only',action='store_true')
    args=parser.parse_args()
    manifest=json.loads((OUT/'sta_manifest.json').read_text())
    assert manifest['netlist_sha256']==hashlib.sha256((OUT/'soc.v').read_bytes()).hexdigest()
    assert all(hashlib.sha256((ROOT/n).read_bytes()).hexdigest()==v for n,v in manifest['synthesis']['sources'].items())
    gate=ROOT/'build/rv32_soc/gate';gate.mkdir(parents=True,exist_ok=True)
    if args.test_only:
        build=json.loads((gate/'build_manifest.json').read_text())
        assert build['sta_manifest']==manifest
        source_hashes=build['sources']
        assert all(hashlib.sha256((ROOT/n).read_bytes()).hexdigest()==v for n,v in source_hashes.items())
        assert hashlib.sha256((gate/'obj/Vrv32_soc').read_bytes()).hexdigest()==build['binary_sha256']
        test(gate,manifest,source_hashes)
        return
    execute(['yosys','-Q','-T','-p',f'read_liberty -ignore_miss_func {TT}; write_verilog -noattr {gate/"cells.v"}'],gate/'models.log')
    # ABC leaves partially unused vector aliases; split them into scalar nets
    # and remove unconnected aliases so event simulation sees the actual DAG.
    execute(['yosys','-Q','-T','-p',f'read_verilog {OUT/"soc.v"}; splitnets rv32_soc; clean -purge; write_verilog -noattr {gate/"soc.v"}'],gate/'split.log')
    sources=[OUT/'soc.v',gate/'soc.v',gate/'cells.v',MEM/(NAME+'.v'),ROOT/'sim/rv32/main.cpp',ROOT/'sim/spi_flash_model.h',ROOT/'ip/i2c/sim/i2c_bus.h']
    source_hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    subprocess.run(['make',str(ROOT/'build/rv32_soc/firmware.bin')],cwd=ROOT,check=True)
    execute(['verilator','--cc','--exe','--build','-j','4','--top-module','rv32_soc',
             '--timing','--timescale','1ns/1ps','-DTX_TIMING_UNIT','--assert','-Wall',
             '-Wno-DECLFILENAME','-Wno-UNUSEDSIGNAL','-Wno-UNUSEDPARAM','-Wno-PINMISSING',
             ROOT/'sim/rv32/sram_vendor.vlt','-MAKEFLAGS','CXX=/usr/bin/g++ LINK=/usr/bin/g++',
             '--Mdir',gate/'obj','-CFLAGS','-std=c++20 -DECOS_TIMED_SRAM',
             gate/'soc.v',gate/'cells.v',MEM/(NAME+'.v'),ROOT/'sim/rv32/main.cpp'],gate/'build.log')
    assert source_hashes=={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    (gate/'build_manifest.json').write_text(json.dumps({'sta_manifest':manifest,'sources':source_hashes,
        'binary_sha256':hashlib.sha256((gate/'obj/Vrv32_soc').read_bytes()).hexdigest()},indent=2)+'\n')
    if not args.build_only:test(gate,manifest,source_hashes)


def test(gate,manifest,source_hashes):
    def case(tclqv):
        log=execute([gate/'obj/Vrv32_soc',ROOT/'build/rv32_soc/firmware.bin',str(tclqv)],gate/f'test_{tclqv}.log')
        assert 'SOC_RV32_PASS' in log and 'Error_Message' not in log and 'Warning_Message' not in log
        print(log,flush=True)
        return log.strip()
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:logs=list(pool.map(case,[6000,7000]))
    assert all(hashlib.sha256((ROOT/n).read_bytes()).hexdigest()==v for n,v in source_hashes.items())
    (gate/'results.json').write_text(json.dumps({'sta_manifest':manifest,'sources':source_hashes,
        'firmware_sha256':hashlib.sha256((ROOT/'build/rv32_soc/firmware.bin').read_bytes()).hexdigest(),
        'standard_cell_delays':'zero; no SDF','sram_model':'original, TX_TIMING_UNIT',
        'results':logs},indent=2)+'\n')


if __name__=='__main__':main()
