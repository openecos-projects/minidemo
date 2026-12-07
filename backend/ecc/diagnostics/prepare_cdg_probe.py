#!/usr/bin/env python3
"""Prepare a minimal CDG generated-clock diagnostic from exact campaign views."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tomllib

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'backend/ecc'))
from prepare import value


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reference',type=Path,required=True)
    p.add_argument('--case',default='cdg-related-clock')
    p.add_argument('--connected-receiver',action='store_true',help='Retain a dangling C receiver net as a negative control')
    p.add_argument('--m2-rail-legalization',action='store_true')
    args=p.parse_args();reference=args.reference.resolve()
    inputs=json.loads((reference/'inputs.json').read_text());config=tomllib.loads((reference/'ecc.toml').read_text())
    project=ROOT/'build/ecc/diagnostics'/args.case;project.mkdir(parents=True,exist_ok=False)
    rtl=ROOT/'backend/ecc/diagnostics'/('cdg_clock_dangling_probe.sv' if args.connected_receiver else 'cdg_clock_probe.sv')
    (project/'sources.f').write_text(str(rtl)+'\n')
    config['design'].update(name='cdg_clock_probe',top='cdg_clock_probe',rtl=['sources.f'])
    params=config['params']
    params['floorplan']['die_builder']['die_size']={'width_micron':600.0,'height_micron':600.0}
    params['floorplan']['core_margin']=[140.0,140.0]
    params['floorplan']['io_placer']['io_cell']['definition_file_path']=str(project/'io.json')
    (project/'io.json').write_bytes((reference/'io.json').read_bytes())
    sections={'design':config['design'],'pdk':{k:v for k,v in config['pdk'].items() if k!='overrides'},
              'pdk.overrides':config['pdk']['overrides'],'flow':config['flow'],
              'params.floorplan':params['floorplan'],
              'params.step.placement.place':params['step']['placement']['place'],
              'params.sta':params['sta'],'params.cts':{'root_input_slew':'0.1'}}
    text='\n\n'.join('['+k+']\n'+'\n'.join(f'{key} = {value(v)}' for key,v in obj.items()) for k,obj in sections.items())+'\n'
    tomllib.loads(text);(project/'ecc.toml').write_text(text)
    sdc='''create_clock -name SYS -period 10 [get_ports clk]
create_generated_clock -name SPI_SCK -source [get_ports clk] -divide_by 2 [get_ports spi_sck]
set_clock_uncertainty -setup 0.20 [all_clocks]
set_clock_uncertainty -hold 0.10 [all_clocks]
set_clock_transition 0.10 [all_clocks]
set_input_delay 0.5 -max -clock SYS [get_ports reset]
set_input_delay 0.1 -min -clock SYS [get_ports reset]
set_input_transition 0.1 [get_ports {clk reset}]
set_load 5.0 [get_ports spi_sck]
'''
    for cell,out in [('u_clk_pad',False),('u_reset_pad',False),('u_spi_sck_pad',True)]:
        for pin,level in [('IE',int(not out)),('OE',int(out))]:
            sdc+=f'set mode_pin [get_pins -hierarchical {{{cell}/{pin}}}]\n'
            sdc+=f'if {{[llength $mode_pin] != 1}} {{error "CDG mode pin count mismatch: {cell}/{pin}"}}\n'
            sdc+=f'set_case_analysis {level} $mode_pin\n'
    for name in ['constraints.sdc','mapped_constraints.sdc']:(project/name).write_text(sdc)
    fields={'primary_clocks':sdc.splitlines()[0],'generated_clocks':'','clock_groups':'',
            'io_constraints':'\n'.join(sdc.splitlines()[1:]),'timing_exceptions':''}
    (project/'timing_inputs.toml').write_text('\n'.join(k+' = '+value(v) for k,v in fields.items())+'\n')
    inputs.update(branch={'id':'diagnostic','name':'CDG related output clock'},
                  source_sha=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                  source_files={str(rtl.relative_to(ROOT)):sha(rtl)},
                  parameters={'source':str(ROOT),'frozen_sdc':True,
                              'm2_rail_legalization':args.m2_rail_legalization},
                  macro_count_expected=0,io_count_expected=3,design_boundary='TOOL_DIAGNOSTIC_NOT_A_SOC_BRANCH',
                  constraint_method='two related clocks; explicit RTL-fixed CDG IE/OE; no false/multicycle exceptions',
                  config_sha256=sha(project/'ecc.toml'),timing_input_sha256=sha(project/'timing_inputs.toml'),
                  constraint_sha256=sha(project/'constraints.sdc'),mapped_constraint_sha256=sha(project/'mapped_constraints.sdc'),
                  io_definition_sha256=sha(project/'io.json'),preparer_sha256=sha(Path(__file__)),
                  reference_inputs_sha256=sha(reference/'inputs.json'))
    (project/'inputs.json').write_text(json.dumps(inputs,indent=2)+'\n');print(project)


if __name__=='__main__':main()
