#!/usr/bin/env python3
"""Create a one-SRAM CTS diagnostic with the campaign's exact released views."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend/ecc"))
from prepare import value


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference", type=Path, required=True)
    p.add_argument("--case", default="sram-clock-m45")
    p.add_argument("--pg-access-lef", type=Path, help="Verified conservative PG access adapter")
    p.add_argument("--macro-placement", type=Path, help="JSON placements for the single macro")
    args = p.parse_args()
    reference = args.reference.resolve()
    inputs = json.loads((reference / "inputs.json").read_text())
    config = tomllib.loads((reference / "ecc.toml").read_text())
    adapter = None
    if args.pg_access_lef:
        derived = args.pg_access_lef.resolve()
        audit = derived.with_suffix('.audit.json')
        adapter = json.loads(audit.read_text())
        original = [Path(f) for f in config['pdk']['overrides']['lefs'] if f.endswith('_ports.lef')]
        if len(original) != 1 or sha(original[0]) != adapter['original_lef_sha256']:
            raise ValueError('PG adapter does not match original macro LEF')
        preserved = adapter['non_pg_content_identical'] or (
            adapter.get('signal_pins_and_original_obstructions_identical') and
            adapter.get('removed_pg_metal_preserved_as_obstructions'))
        if sha(derived) != adapter['derived_lef_sha256'] or not preserved:
            raise ValueError('PG adapter audit mismatch')
        config['pdk']['overrides']['lefs'] = [str(derived) if f == str(original[0]) else f
                                              for f in config['pdk']['overrides']['lefs']]
        inputs['view_sha256'][str(derived)] = sha(derived)
        inputs['view_sha256'][str(audit)] = sha(audit)
    project = ROOT / "build/ecc/diagnostics" / args.case
    project.mkdir(parents=True, exist_ok=False)
    rtl = ROOT / "backend/ecc/diagnostics/sram_clock_probe.sv"
    (project / "sources.f").write_text(str(rtl) + "\n")
    config["design"].update(name="sram_clock_probe", top="sram_clock_probe", rtl=["sources.f"])
    sections = {"design": config["design"], "pdk": {k:v for k,v in config["pdk"].items() if k != "overrides"},
                "pdk.overrides":config["pdk"]["overrides"], "flow":config["flow"],
                "params.floorplan":config["params"]["floorplan"],
                "params.step.placement.place":config["params"]["step"]["placement"]["place"],
                "params.sta":config["params"]["sta"], "params.cts":{"root_input_slew":"0.1"}}
    if args.macro_placement:
        placements = json.loads(args.macro_placement.read_text())
        if len(placements) != 1 or placements[0]['instance'] != 'memory':
            raise ValueError('expected one memory placement')
        sections['params.macro'] = {'placements': placements}
    text="\n\n".join('['+k+']\n'+'\n'.join(f'{key} = {value(v)}' for key,v in obj.items()) for k,obj in sections.items())+'\n'
    (project / "ecc.toml").write_text(text)
    sdc = '''create_clock -name SYS -period 10 [get_ports clk]
set_clock_uncertainty -setup 0.20 [get_clocks SYS]
set_clock_uncertainty -hold 0.10 [get_clocks SYS]
set_clock_transition 0.10 [get_clocks SYS]
set_input_delay 1 -max -clock SYS [get_ports {address* write_data* write_enable}]
set_input_delay 0 -min -clock SYS [get_ports {address* write_data* write_enable}]
set_input_transition 0.1 [get_ports {address* write_data* write_enable}]
set_output_delay 1 -max -clock SYS [get_ports read_data*]
set_output_delay 0 -min -clock SYS [get_ports read_data*]
set_load 0.05 [get_ports read_data*]
set_max_fanout 16 [current_design]
set_max_transition 0.75 [current_design]
set_case_analysis 0 [get_pins -hierarchical */MARE]
set_case_analysis 0 [get_pins -hierarchical {*/MAR[0] */MAR[1] */MAR[2]}]
set_case_analysis 1 [get_pins -hierarchical {*/MAR[3]}]
'''
    for filename in ['constraints.sdc','mapped_constraints.sdc']:
        (project / filename).write_text(sdc)
    fields={'primary_clocks':sdc.splitlines()[0], 'generated_clocks':'', 'clock_groups':'',
            'io_constraints':'\n'.join(sdc.splitlines()[1:]), 'timing_exceptions':''}
    (project/'timing_inputs.toml').write_text('\n'.join(k+' = '+value(v) for k,v in fields.items())+'\n')
    inputs.update(branch={'id':'diagnostic','name':'single SRAM physical clock probe'},
                  source_sha=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                  source_files={str(rtl.relative_to(ROOT)):sha(rtl)},
                  parameters={'source':str(ROOT),'frozen_sdc':True},
                  macro_count_expected=1,io_count_expected=0,
                  design_boundary='TOOL_DIAGNOSTIC_NOT_A_SOC_BRANCH',
                  constraint_method='frozen full SDC with one clock, no timing exceptions',
                  reference_inputs_sha256=sha(reference/'inputs.json'),
                  config_sha256=sha(project/'ecc.toml'),
                  timing_input_sha256=sha(project/'timing_inputs.toml'),
                  constraint_sha256=sha(project/'constraints.sdc'),
                  mapped_constraint_sha256=sha(project/'mapped_constraints.sdc'),
                  preparer_sha256=sha(Path(__file__)))
    if adapter:
        inputs['pg_access_adapter'] = adapter
    if args.macro_placement:
        inputs['macro_placement_input_sha256'] = sha(args.macro_placement)
    (project/'inputs.json').write_text(json.dumps(inputs,indent=2)+'\n')
    print(project)


if __name__ == '__main__':
    main()
