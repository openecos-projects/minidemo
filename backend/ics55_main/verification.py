#!/usr/bin/env python3
"""Content-bound functional and mapped/physical netlist validation."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
from common import ROOT, MEM, MEM_NAME, ROM, ROM_NAME, dump, libraries, manifest, rom_library, run, sha, tool, verify


def gate(base):
    out=base/'verification';out.mkdir()
    sim=out/'simulation';sim.mkdir()
    std,_,_=libraries()
    source=base/'synthesis/soc.v'
    sys.path.insert(0,str(ROOT/'ip/bootrom/sim'))
    from verilator_model import generate
    rom_adapter=generate(out/'rom_model_verilator.v')
    files=[source,std,MEM/(MEM_NAME+'.v'),ROM/(ROM_NAME+'.v'),ROM/(ROM_NAME+'.romcode'),ROM/(ROM_NAME+'.lef'),ROM/(ROM_NAME+'.gds'),ROOT/'ip/bootrom/sim/verilator_model.py',ROM/'artifact_manifest.json',
           *(rom_library(c) for c in ['tt','ss125','ssm40','ff125','ffm40']),ROOT/'sim/rv32/main.cpp',ROOT/'sim/spi_flash_model.h',
           ROOT/'ip/i2c/sim/i2c_bus.h',ROOT/'sw/rv32/start.S',ROOT/'sw/rv32/main.c',ROOT/'sw/rv32/link.ld',
           ROOT/'sim/rv32/muldiv_vectors.py',ROOT/'sim/rv32/build.py',ROOT/'tools/project_env.py',ROOT/'sim/rv32/Makefile',Path(__file__),ROOT/'backend/ics55_main/common.py']
    def filelist(path):
        files.append(path)
        for line in path.read_text().splitlines():
            line=line.strip()
            if line.startswith('-f '):filelist(ROOT/line[3:])
            elif line and not line.startswith(('+','#','//')):files.append(ROOT/line)
    filelist(ROOT/'rtl/rv32_chip.f')
    for directory in ['rtl/include','ip/uart/rtl','ip/i2c/rtl']:
        files.extend(p for p in (ROOT/directory).iterdir() if p.suffix in ['.vh','.svh'])
    files.extend(ROOT/name for name in ['Makefile','sim/rv32/chip_test_top.sv','sim/asic/cdg_functional.v',
        'ip/sram/sim/cx55_sram_model.sv','sim/asic/lint.vlt','sim/rv32/sram_vendor.vlt',
        'sim/asic/cdg_check.py','sim/asic/cdg_pad_tb.sv','sim/asic/fixed_output_check.py',
        'sim/asic/fixed_output_tb.sv','lib/vendor/icsIOA_N55_3P3.v','lib/vendor/IC055L_GPIO3P3V_CDG.v'])
    files.extend(Path(tool(name)) for name in ['yosys','verilator','iverilog','vvp'])
    files.append(Path(os.environ['CROSS_COMPILE']+'gcc'))
    packer=ROOT/'ip/bootrom/tools/image.py'
    if packer.exists():files.append(packer)
    inputs=manifest(out,files)
    for check,directory in [('cdg_check','cdg_io'),('fixed_output_check','cdg_fixed_output')]:
        code=(f'import runpy; from pathlib import Path; n=runpy.run_path({str(ROOT/"sim/asic"/(check+".py"))!r}); '
              f'n["main"].__globals__["OUT"]=Path({str(out/directory)!r}); n["main"]()')
        run([sys.executable,'-c',code],out/(check+'.log'))
    run(['make',f'RV32_OUT={sim}',f'VERILATOR={tool("verilator")}',f'CROSS_COMPILE={os.environ["CROSS_COMPILE"]}',
         'JOBS=4','rv32-chip-test'],out/'rtl_chip.log')
    assert 'SOC_RV32_PASS' in (out/'rtl_chip.log').read_text()
    run([tool('yosys'),'-Q','-T','-p',f'read_liberty -ignore_miss_func {std}; write_verilog -noattr {out}/cells.v'],out/'models.log')
    run([tool('yosys'),'-Q','-T','-p',f'read_verilog {source}; splitnets rv32_soc; clean -purge; write_verilog -noattr {out}/soc.v'],out/'split.log')
    run([sys.executable,ROOT/'sim/rv32/build.py','--profile','vendor','--binary',out/'gate/Vrv32_soc','--runtime-input',ROM/(ROM_NAME+'.romcode'),'--runtime-input',ROM/(ROM_NAME+'.v'),'--runtime-input',ROOT/'ip/bootrom/sim/verilator_model.py','--',tool('verilator'),'--cc','--exe','--build','-j','4','--top-module','rv32_soc',
         '--timing','--timescale','1ns/1ps','-DTX_TIMING_UNIT','--assert','-Wall',
         '-Wno-DECLFILENAME','-Wno-UNUSEDSIGNAL','-Wno-UNUSEDPARAM','-Wno-PINMISSING',
         ROOT/'sim/rv32/sram_vendor.vlt','-MAKEFLAGS','CXX=/usr/bin/g++ LINK=/usr/bin/g++',
         '--Mdir',out/'gate','-CFLAGS','-std=c++20 -DECOS_TIMED_SRAM',
         out/'soc.v',out/'cells.v',MEM/(MEM_NAME+'.v'),rom_adapter,ROOT/'sim/rv32/main.cpp'],out/'gate_build.log')
    reference={}
    run(['make',f'RV32_OUT={sim}',f'VERILATOR={tool("verilator")}',f'CROSS_COMPILE={os.environ["CROSS_COMPILE"]}',
         'JOBS=2',sim/'obj/Vrv32_soc',sim/'vendor/Vrv32_soc'],out/'reference_build.log')
    for profile in ['obj','vendor']:
        for delay in [6000,7000]:
            text=run([sim/profile/'Vrv32_soc',sim/'firmware.bin',str(delay)],out/f'{profile}_{delay}.log')
            match=re.search(r'SOC_RV32_PASS [^\n]+',text)
            assert match and 'Error_Message' not in text and 'Warning_Message' not in text
            if profile=='obj':reference[delay]=match[0]
            else:assert match[0]==reference[delay],('RTL/vendor cycle mismatch',delay,match[0],reference[delay])
    version=run([tool('verilator'),'--version'],out/'verilator_version.log').strip()
    results=[]
    for delay in [6000,7000]:
        text=run([out/'gate/Vrv32_soc',sim/'firmware.bin',str(delay)],out/f'gate_{delay}.log',cwd=ROM)
        assert 'SOC_RV32_PASS' in text and 'Error_Message' not in text and 'Warning_Message' not in text
        assert re.search(r'SOC_RV32_PASS [^\n]+',text)[0]==reference[delay],('RTL/gate cycle mismatch',delay)
        results.append(text.strip());print(text.strip(),flush=True)
    sys.path.insert(0,str(ROOT/'sim/rv32'))
    from build import validate_binary
    for binary in [out/'gate/Vrv32_soc',sim/'obj/Vrv32_soc',sim/'vendor/Vrv32_soc',sim/'chip/Vrv32_asic_test',sim/'firmware.elf']:validate_binary(binary)
    verify(inputs)
    dump(out/'results.json',{'status':'PASS_FUNCTIONAL_MAPPING','rtl_chip':True,'rtl_vendor_gate_cycle_match':True,'rtl_reference':reference,'verilator_version':version,'gate_manifest_sha256':sha(out/'gate/Vrv32_soc.manifest.json'),'cdg_four_state_checks':True,'gate_runs':results,
        'firmware_sha256':sha(sim/'firmware.bin'),'gate_binary_sha256':sha(out/'gate/Vrv32_soc'),
        'scope':'WDG restart and peripheral program regression. Library-derived zero-delay standard cells, original SRAM model and generated ROM event-delay model with checked two-state adapter; no SDF or four-state timing signoff.'})


def equivalence(base):
    out=base/'equivalence';out.mkdir()
    env=dict(os.environ,CX55_STD_LIB=str(libraries()[0]))
    text=run([sys.executable,ROOT/'backend/physical/equivalence.py',
        '--gold',base/'physical/input.v','--netlist',base/'physical/routed.v','--out',out,
        '--tie-high','TIEHIX1_9TSVT','--tie-low','TIELOX1_9TSVT'],out/'driver.log',env=env)
    print(text[-2000:],flush=True)


def main():
    p=argparse.ArgumentParser();p.add_argument('--run',required=True);p.add_argument('--stage',choices=['gate','equivalence'],required=True)
    a=p.parse_args();assert re.fullmatch(r'[A-Za-z0-9_-]+',a.run)
    base=ROOT/'build/pdk_ics55_main'/a.run
    (gate if a.stage=='gate' else equivalence)(base)


if __name__=='__main__':main()
