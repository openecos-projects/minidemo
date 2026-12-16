#!/usr/bin/env python3
"""Map the RV32 SoC including 32 real CX55 SRAM macros and peripherals."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[2] / "tools"))
from project_env import std_lib_dir, tool

import hashlib
import argparse
import json
import sys
from pathlib import Path
from build import source_files, sha
import re
import subprocess

ROOT=Path(__file__).resolve().parents[2]
_project_sys.path.insert(0, str(ROOT/'backend/ics55_main'))
from common import ROM, ROM_NAME, rom_library
OUT=ROOT/'build/rv32_soc/eval'
LIBDIR=Path(str(std_lib_dir()))
NAME='ics55_ecos_sram_512x32_m4_vt2_ports'
MEM=ROOT/'lib/sram'/NAME
TT=LIBDIR/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib'
MTT=MEM/(NAME+'_tt1p2v25cctyp.lib')
ROM_LIBS=[rom_library(c) for c in ['tt','ss125','ssm40','ff125','ffm40']]
ROM_TT=ROM_LIBS[0]


def execute(args,path):
    r=subprocess.run(list(map(str,args)),cwd=ROOT,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=900)
    path.write_text(r.stdout)
    if r.returncode or re.search(r'(^|\n)Error:',r.stdout):raise RuntimeError(str(path)+'\n'+r.stdout[-2000:])
    return r.stdout


def main():
    global OUT, TT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,default=OUT)
    parser.add_argument('--std-lib',type=Path,default=TT)
    parser.add_argument('--abc-driver',default='BUFX2H7R')
    args=parser.parse_args()
    OUT=args.out.resolve();TT=args.std_lib.resolve()
    assert re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',args.abc_driver)
    OUT.mkdir(parents=True,exist_ok=True)
    sources=[]
    def read_list(path):
        for line in path.read_text().splitlines():
            line=line.strip()
            if line.startswith('-f '):read_list(ROOT/line[3:])
            elif line and not line.startswith(('+','#')):sources.append(ROOT/line)
    read_list(ROOT/'rtl/rv32_soc.f')
    graph=source_files(['yosys','-Irtl/include','-Iip/uart/rtl','-Iip/i2c/rtl','-f','rtl/rv32_soc.f'],include_build_files=False)
    source_hashes={str(p.relative_to(ROOT)):sha(p) for p in graph}
    executable=Path(tool('yosys')).resolve()
    tool_inputs=[executable]
    for name in ['yosys','yosys-abc']:
        for path in [executable.with_name(name),executable.parent.parent/'libexec'/name]:
            if path.is_file():tool_inputs.append(path)
    rom_views=[*(ROM/(ROM_NAME+suffix) for suffix in ['.gds','.lef','.v','.romcode','_stub.v']),ROM/'artifact_manifest.json',ROM/'generation.json']
    tracked=[*graph,TT,MTT,*ROM_LIBS,*rom_views,ROOT/'ip/bootrom/tools/build_rom.py',ROOT/'ip/bootrom/sw/boot.c',ROOT/'ip/bootrom/sw/start.S',ROOT/'ip/bootrom/sw/link.ld',Path(__file__),ROOT/'sim/rv32/build.py',ROOT/'tools/project_env.py',*tool_inputs]
    inputs={str(p.resolve()):sha(p) for p in tracked}
    execute([sys.executable,ROOT/'ip/bootrom/tools/build_rom.py','--check','--out',OUT/'bootrom_check'],OUT/'bootrom_check.log')
    (OUT/'abc.constr').write_text(f'set_driving_cell {args.abc_driver}\nset_load 15\n')
    (OUT/'synth.ys').write_text('\n'.join([
        f'read_liberty -lib -ignore_miss_func {MTT}',
        f'read_liberty -lib -ignore_miss_func {ROM_TT}',
        'read_verilog -sv -D ECOS_BOOTROM_MACRO -Irtl/include -Iip/uart/rtl -Iip/i2c/rtl '+' '.join(map(str,sources)),
        'hierarchy -check -top rv32_soc','synth -top rv32_soc -flatten -noabc',
        'check -assert','select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*',
        f'dfflibmap -liberty {TT}',f'abc -liberty {TT} -D 10000 -constr {OUT/"abc.constr"}',
        'clean',f'read_liberty -lib -ignore_miss_func {TT}','check -assert',
        f'write_verilog -noattr -simple-lhs {OUT/"raw.v"}',f'write_json {OUT/"raw.json"}',
        f'tee -o {OUT/"stats.json"} stat -json -liberty {TT} -liberty {MTT} -liberty {ROM_TT}'])+'\n')
    execute([tool('yosys'),'-Q','-T','-s',OUT/'synth.ys'],OUT/'synth.log')
    d=json.loads((OUT/'raw.json').read_text());m=d['modules']['rv32_soc'];cells=m['cells']
    assert sum(c['type']==NAME for c in cells.values())==32
    assert sum(c['type']==ROM_NAME for c in cells.values())==1
    rom_cell=next(c for c in cells.values() if c['type']==ROM_NAME)
    assert rom_cell['connections']['MARE']==['0'] and rom_cell['connections']['MAR']==['0','0','0','1'],'ROM repair pins must match STA case analysis'
    # Stable endpoints for the genuinely asynchronous IO boundary.
    bindings={}
    for stable,fragment in [('spi_miso_capture','flash.miso_sample'),
                            ('uart_rx_meta','i_uart_sync_flops.flop_0'),
                            ('uart_rx_sync','i_uart_sync_flops.sync_dat_o')]:
        matches=[(n,v) for n,v in m['netnames'].items() if n.endswith(fragment)]
        assert len(matches)==1,(fragment,matches)
        name,net=matches[0]
        owners=[n for n,c in cells.items() if c['type'].startswith('DFF') and c['connections'].get('Q')==net['bits']]
        assert len(owners)==1,(fragment,owners)
        cells[stable]=cells.pop(owners[0]);bindings[stable]=name
    for line in ('scl','sda'):
        fragment='i2c.u_i2c_master_byte_ctrl.u_i2c_master_bit_ctrl.r_c'+line.upper()
        matches=[v for n,v in m['netnames'].items() if n.endswith(fragment)]
        assert len(matches)==1,(fragment,matches)
        for stage in range(2):
            bit=matches[0]['bits'][stage]
            owners=[n for n,c in cells.items() if c['type'].startswith('DFF') and c['connections'].get('Q')==[bit]]
            assert len(owners)==1,owners
            name=f'i2c_{line}_'+('meta' if stage==0 else 'sync')
            cells[name]=cells.pop(owners[0]);bindings[name]=fragment+f'[{stage}]'
    for stage in ['meta','data']:
        fragment='gpio.sync_'+stage
        matches=[v for n,v in m['netnames'].items() if n.endswith(fragment)]
        assert len(matches)==1 and len(matches[0]['bits'])==8
        for pin,bit in enumerate(matches[0]['bits']):
            owners=[n for n,c in cells.items() if c['type'].startswith('DFF') and c['connections'].get('Q')==[bit]]
            assert len(owners)==1
            name=f'gpio_{pin}_'+('meta' if stage=='meta' else 'sync')
            cells[name]=cells.pop(owners[0]);bindings[name]=fragment+f'[{pin}]'
    for line in ['ext','cap']:
        for stage in ['meta','sync']:
            fragment=f'gptimer.{line}_{stage}'
            matches=[v for n,v in m['netnames'].items() if n.endswith(fragment)]
            assert len(matches)==1 and len(matches[0]['bits'])==1
            owners=[n for n,c in cells.items() if c['type'].startswith('DFF') and c['connections'].get('Q')==matches[0]['bits']]
            assert len(owners)==1
            stable=f'gptimer_{line}_{stage}';cells[stable]=cells.pop(owners[0]);bindings[stable]=fragment
    for stage in ['meta','sync']:
        fragment='wdg.rtc_'+stage
        matches=[v for n,v in m['netnames'].items() if n.endswith(fragment)]
        assert len(matches)==1 and len(matches[0]['bits'])==1
        owners=[n for n,c in cells.items() if c['type'].startswith('DFF') and c['connections'].get('Q')==matches[0]['bits']]
        assert len(owners)==1
        stable='wdg_rtc_'+stage;cells[stable]=cells.pop(owners[0]);bindings[stable]=fragment
    (OUT/'bound.json').write_text(json.dumps(d))
    (OUT/'bind.ys').write_text(f'read_json {OUT/"bound.json"}\nhierarchy -check -top rv32_soc\ncheck -assert\nwrite_verilog -noattr -simple-lhs {OUT/"soc.v"}\n')
    execute([tool('yosys'),'-Q','-T','-s',OUT/'bind.ys'],OUT/'bind.log')
    assert inputs=={str(p.resolve()):sha(p) for p in tracked}, 'synthesis input changed during run'
    manifest={'sources':source_hashes,'inputs':inputs,
              'artifacts':{name:sha(OUT/name) for name in ['soc.v','raw.v','raw.json','bound.json','stats.json','synth.ys','synth.log','bind.ys','bind.log','abc.constr']},
              'macro_count':32,'rom_macro_count':1,'bindings':bindings,'standard_cell_library':str(TT),'macro_library':str(MTT),'rom_macro_library':str(ROM_TT)}
    (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print('SOC_SYNTH_PASS real_sram_macros=32 real_rom_macros=1',flush=True)


if __name__=='__main__':main()
