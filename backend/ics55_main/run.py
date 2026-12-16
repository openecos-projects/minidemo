#!/usr/bin/env python3
"""Run an isolated 9T/CDG backend evaluation; preserve every stage directory."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
from common import ROOT, MEM, MEM_NAME, ROM, ROM_NAME, PDK_SHA, dump, libraries, manifest, pdk, rom_library, run, sha, slacks, structural_netlist, tool, verify


def chip(base):
    out = base/'chip'; out.mkdir()
    soc = base/'synthesis/soc.v'
    bound = json.loads((base/'synthesis/manifest.json').read_text())
    for name, digest in bound['sources'].items():
        assert sha(ROOT/name) == digest
    std, memory, io = libraries()
    rom = rom_library('tt')
    sources = [ROOT/'rtl/rv32_asic_top.sv', ROOT/'lib/tc_io.sv', ROOT/'rtl/i2c_pad.sv', ROOT/'rtl/gpio_pad.sv']
    inputs = manifest(out, [soc, std, memory, rom, io, ROM/(ROM_NAME+'.lef'), ROM/(ROM_NAME+'.gds'), Path(tool('yosys')), Path(__file__), ROOT/'backend/ics55_main/common.py', *sources])
    wrapper = sources[0].read_text()
    old = 'rv32_soc #(.SRAM_SIM_MODEL(SRAM_SIM_MODEL)) u_soc'
    assert wrapper.count(old) == 1
    (out/'wrapper.sv').write_text(wrapper.replace(old, 'rv32_soc u_soc'))
    script = '\n'.join([
        *(f'read_liberty -lib -ignore_miss_func {lib}' for lib in [std, memory, rom, io]),
        f'read_verilog {soc}',
        f'read_verilog -sv -DPDK_CX55_CDG {" ".join(map(str,sources[1:]))} {out}/wrapper.sv',
        'hierarchy -check -top rv32_asic_top', 'synth -top rv32_asic_top -flatten -noabc',
        f'dfflibmap -liberty {std}', f'abc -liberty {std}', 'clean', 'check -assert',
        f'select -assert-count 32 t:{MEM_NAME}', f'select -assert-count 1 t:{ROM_NAME}', 'select -assert-count 19 t:PDBSDU',
        'select -assert-none t:P65_1233_PBMUX t:$dlatch t:$adlatch t:$_DLATCH_*',
        f'write_verilog -noattr -simple-lhs {out}/chip.v', f'write_json {out}/chip.json',
        f'tee -o {out}/stats.json stat -json -liberty {std} -liberty {memory} -liberty {rom} -liberty {io}'])
    (out/'synth.ys').write_text(script+'\n')
    run([tool('yosys'),'-Q','-T','-s',out/'synth.ys'],out/'synth.log')
    model = json.loads((out/'chip.json').read_text())['modules']['rv32_asic_top']
    pads = [c for c in model['cells'].values() if c['type']=='PDBSDU']
    assert len(pads)==19
    for name, port in model['ports'].items():
        for bit in port['bits']:
            matches = [p for p in pads if p['connections']['PAD']==[bit]]
            assert len(matches)==1, name
            pins = matches[0]['connections']
            assert pins['PU']==pins['PD']==['0']
            assert pins['S0']==pins['S1']==['1'] and pins['S2']==['0']
            if name=='gpio':
                assert pins['IE']==['1'] and pins['ST']==['0']
                assert isinstance(pins['OE'][0],int) and isinstance(pins['A'][0],int)
            elif name in ('i2c_scl','i2c_sda'):
                assert pins['IE']==pins['ST']==['1'] and pins['A']==['0']
                assert isinstance(pins['OE'][0],int)
            else:
                is_input = name in ('clk','reset','uart_rx','spi_miso')
                assert pins['IE']==[str(int(is_input))] and pins['OE']==[str(int(not is_input))]
                assert pins['ST']==['1' if name=='reset' else '0']
                if not is_input:
                    assert pins.get('C',[])==[], (name,pins.get('C'))
    verify(inputs)
    dump(out/'results.json',{'status':'PASS_CDG_MAPPING','pads':19,'sram_macros':32,'rom_macros':1,
         'netlist_sha256':sha(out/'chip.v'),'source_manifest_sha256':sha(out/'inputs.json')})
    print('CHIP_SYNTH_PASS 19 CDG pads, 32 SRAM macros, 1 ROM macro',flush=True)


def sta(base):
    out=base/'sta';out.mkdir()
    results=[]
    import prelayout
    for boundary in prelayout.TOPS:
        source,source_sdc=prelayout.sources(base,boundary)
        structural_netlist(source,out/f'{boundary}.v')
        (out/f'{boundary}.sdc').write_text(prelayout.constraints(out,boundary,source_sdc))
        for corner in prelayout.CORNERS:
            case=out/f'{boundary}_{corner}';case.mkdir()
            tcl=case/'run.tcl'
            tcl.write_text(prelayout.script(out,boundary,corner))
            inputs=manifest(case,prelayout.inputs(base,boundary,corner))
            run([tool('sta'),'-exit',tcl],case/'sta.log',timeout=300)
            verify(inputs)
            result=prelayout.measure(case,boundary,corner)
            results.append(result);dump(case/'results.json',result)
            dump(out/'results.json',{'status':'RECORDED','views':results,'scope':'Mapped pre-placement timing, no wire RC or CTS; violations retained.'})
            print('STA',boundary,corner,result['setup_ns'],result['hold_ns'],result['violation_report_entries'],flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',required=True)
    parser.add_argument('--stage',required=True,choices=['chip','sta','physical','post-route'])
    parser.add_argument('--resume-cts',help='Completed physical stage with a content-matched cts.odb checkpoint')
    args=parser.parse_args()
    assert re.fullmatch(r'[A-Za-z0-9_-]+',args.run)
    base=ROOT/'build/pdk_ics55_main'/args.run
    assert base.is_dir()
    if args.stage=='chip':chip(base)
    elif args.stage=='sta':sta(base)
    else:
        from physical import physical, post_route
        if args.stage=='physical':physical(base,args.resume_cts)
        else:post_route(base)


if __name__=='__main__':main()
