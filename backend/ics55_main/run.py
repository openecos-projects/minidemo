#!/usr/bin/env python3
"""Run an isolated 9T/CDG backend evaluation; preserve every stage directory."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
from common import ROOT, MEM, MEM_NAME, PDK_SHA, dump, libraries, manifest, pdk, run, sha, slacks, structural_netlist, tool, verify


def chip(base):
    out = base/'chip'; out.mkdir()
    soc = base/'synthesis/soc.v'
    bound = json.loads((base/'synthesis/manifest.json').read_text())
    for name, digest in bound['sources'].items():
        assert sha(ROOT/name) == digest
    std, memory, io = libraries()
    sources = [ROOT/'rtl/rv32_asic_top.sv', ROOT/'lib/tc_io.sv', ROOT/'rtl/i2c_pad.sv', ROOT/'rtl/gpio_pad.sv']
    inputs = manifest(out, [soc, std, memory, io, Path(tool('yosys')), Path(__file__), ROOT/'backend/ics55_main/common.py', *sources])
    wrapper = sources[0].read_text()
    old = 'rv32_soc #(.SRAM_SIM_MODEL(SRAM_SIM_MODEL)) u_soc'
    assert wrapper.count(old) == 1
    (out/'wrapper.sv').write_text(wrapper.replace(old, 'rv32_soc u_soc'))
    script = '\n'.join([
        *(f'read_liberty -lib -ignore_miss_func {lib}' for lib in [std, memory, io]),
        f'read_verilog {soc}',
        f'read_verilog -sv -DPDK_CX55_CDG {" ".join(map(str,sources[1:]))} {out}/wrapper.sv',
        'hierarchy -check -top rv32_asic_top', 'synth -top rv32_asic_top -flatten -noabc',
        f'dfflibmap -liberty {std}', f'abc -liberty {std}', 'clean', 'check -assert',
        f'select -assert-count 32 t:{MEM_NAME}', 'select -assert-count 19 t:PDBSDU',
        'select -assert-none t:P65_1233_PBMUX t:$dlatch t:$adlatch t:$_DLATCH_*',
        f'write_verilog -noattr -simple-lhs {out}/chip.v', f'write_json {out}/chip.json',
        f'tee -o {out}/stats.json stat -json -liberty {std} -liberty {memory} -liberty {io}'])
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
    dump(out/'results.json',{'status':'PASS_CDG_MAPPING','pads':19,'sram_macros':32,
         'netlist_sha256':sha(out/'chip.v'),'source_manifest_sha256':sha(out/'inputs.json')})
    print('CHIP_SYNTH_PASS 19 CDG pads, 32 SRAM macros',flush=True)


def sta(base):
    out=base/'sta';out.mkdir()
    results=[]
    for boundary,top,net,source_sdc in [
        ('soc','rv32_soc',base/'synthesis/soc.v',ROOT/'backend/rv32/sta.sdc'),
        ('chip','rv32_asic_top',base/'chip/chip.v',ROOT/'backend/rv32/chip_sta.sdc')]:
        sdc=out/(boundary+'.sdc')
        net=structural_netlist(net,out/(boundary+'.v'))
        # Preserve interface budgets and exceptions. Resolve the wrapper cell
        # names from this mapping rather than relying on old reset FF names.
        text=source_sdc.read_text().replace('H7CR','9TSVT').replace('N55','CDG')
        extra_inputs=[]
        if boundary=='chip':
            # write_verilog assigns short names to internal $ cells. Inspect
            # the re-read exported netlist, whose names STA actually sees.
            mapped=out/'chip.after.json';extra_inputs.append(mapped)
            model=json.loads(mapped.read_text())['modules'][top]
            wrappers=[name for name,cell in model['cells'].items()
                      if cell['type'] not in ('PDBSDU','$scopeinfo') and not name.startswith('u_soc.')]
            assert wrappers and all(re.fullmatch(r'[A-Za-z0-9_]+',name) for name in wrappers)
            old='{u_soc.*/* chip_buf_*/* reset_sync_*/*}'
            assert text.count(old)==1
            text=text.replace(old,'{u_soc.*/* '+' '.join(name+'/*' for name in wrappers)+'}')
            text=text.replace('limits (5 ns),','limits,')
            text=text.replace('Native open-drain I2C: data control stays timed;',
                              'CDG open-drain I2C: output-enable control stays timed;')
            text=text.replace('Dynamic output-enable characterization supports up to 0.5 pF external load.',
                              'Board-level GPIO load assumption is 0.5 pF; use actual pad Liberty limits.')
        sdc.write_text(text)
        for corner in ['tt','ss125','ssm40','ff125','ffm40']:
            libs=libraries(corner)[:3 if boundary=='chip' else 2]
            case=out/f'{boundary}_{corner}';case.mkdir()
            inputs=manifest(case,[net,source_sdc,sdc,*extra_inputs,*libs,Path(tool('sta')),Path(__file__),ROOT/'backend/ics55_main/common.py'])
            tcl=case/'run.tcl'
            tcl.write_text('\n'.join([*(f'read_liberty {{{lib}}}' for lib in libs),
                f'read_verilog {{{net}}}',f'link_design {top}','set SYS_PERIOD_NS 10.0',f'source {{{sdc}}}',
                'puts "CONSTRAINT_AUDIT"','check_setup -verbose',
                'puts "SETUP_PATHS"','report_checks -path_delay max -group_count 5 -digits 4',
                'puts "HOLD_PATHS"','report_checks -path_delay min -group_count 5 -digits 4',
                'puts "ELECTRICAL_RULES"',
                'report_check_types -all_violators -digits 4','exit'])+'\n')
            log=run([tool('sta'),'-exit',tcl],case/'sta.log',timeout=300)
            verify(inputs)
            values={}
            for key,start,end in [('setup_ns','SETUP_PATHS','HOLD_PATHS'),('hold_ns','HOLD_PATHS','ELECTRICAL_RULES')]:
                block=log.split(start+'\n')[1].split(end+'\n')[0]
                margins=[float(v) for v in re.findall(r'(-?\d+\.\d+)\s+slack \(',block)]
                assert margins,'Missing paths'
                values[key]=min(margins)
            result={'boundary':boundary,'corner':corner,'period_ns':10.,**values,
                    'violation_report_entries':log.count('(VIOLATED)'),
                    'warnings':[s for s in log.splitlines() if 'Warning:' in s]}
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
