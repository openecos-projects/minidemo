#!/usr/bin/env python3
"""Independently inspect ECC routed artifacts with OpenROAD's OpenSTA.

This diagnostic uses identical released libraries, SDC and SPEF. It does not
replace ECC signoff, suppress violations, or reuse a legacy implementation.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tomllib

from escape_spef_scalars import escape_scalars


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def quoted(value):
    if any(c in str(value) for c in '{}\n\r'):
        raise ValueError('unsupported Tcl name')
    return '{'+str(value)+'}'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    p.add_argument('--workspace', required=True)
    p.add_argument('--corner', required=True, help='ECC liberty corner, such as MIN or MAX')
    p.add_argument('--rc', required=True)
    p.add_argument('--openroad', type=Path, required=True)
    p.add_argument('--cpus', required=True)
    p.add_argument('--to-pin', action='append', default=[])
    p.add_argument('--to-port', action='append', default=[])
    p.add_argument('--from-port', action='append', default=[])
    p.add_argument('--report-worst-paths', action='store_true',
                   help='Include the worst min/max paths in each clock group for optimization diagnosis')
    p.add_argument('--netlist-kind', choices=['lec', 'filler'], default='lec',
                   help='LEC comparison netlist or the original post-filler Verilog')
    p.add_argument('--escape-spef-scalar', action='append', default=[],
                   help='Explicit escaped scalar wire name for an isolated SPEF reader compatibility probe')
    p.add_argument('--omit-pin-slew-limit-for-path-diagnostic', action='store_true',
                   help='Explicitly omit the unsupported per-pin slew target in an isolated copy; disallows DRV acceptance')
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    project = args.project.resolve()
    ws = project/args.workspace
    manifest = project/'inputs.json'
    inputs = json.loads(manifest.read_text())
    db = json.loads((ws/'config/db_ecc.json').read_text())
    sta = json.loads((ws/'config/sta_ecc.json').read_text())
    corners = [v for v in sta['liberty'] if v['corner'] == args.corner]
    if len(corners) != 1:
        raise ValueError('ambiguous or missing PVT corner')
    corner = corners[0]
    libs = [Path(v) for v in corner['path']]
    lefs = [Path(v) for v in [db['INPUT']['tech_lef_path'], *db['INPUT']['lef_paths']]]
    for view in libs+lefs:
        if sha(view) != inputs['view_sha256'][str(view)]:
            raise ValueError('view changed: '+str(view))
    design = tomllib.loads((project/'ecc.toml').read_text())['design']
    top = design['top']
    temp = str(corner['temperature']).replace('-', 'm')
    net = (ws/'17_post_route_lec_kepler_formal/data/gate_compare.v'
           if args.netlist_kind == 'lec'
           else ws/'13_filler_ecc/output'/f'{design["name"]}_filler.v.gz')
    spef = ws/'18_rcx_ecc/output'/f'{top}_{args.rc}_{temp}C.spef'
    sdcs = list((ws/'origin/post_CTS').glob('*.ecc.tcl'))
    if len(sdcs) != 1:
        raise ValueError('expected one frozen full SDC')
    sdc = sdcs[0]
    # Freeze the actual constraint body too, not only ECC's source wrapper.
    sources = re.findall(r'^source "([^"\n]+)"$', sdc.read_text(), re.M)
    if len(sources) != 1:
        raise ValueError('expected exactly one frozen SDC body')
    sdc_body = Path(sources[0])
    if sha(sdc_body) != inputs['mapped_constraint_sha256']:
        raise ValueError('frozen full SDC does not match the input manifest')
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    read_spef = spef
    name_adapter = None
    read_sdc = sdc
    constraint_adapter = None
    if args.omit_pin_slew_limit_for_path_diagnostic:
        line = 'set_max_transition 0.75 [get_pins -hierarchical {u_soc.*/* chip_buf_*/* reset_sync_*/*}]'
        body = sdc_body.read_text()
        if body.splitlines().count(line) != 1:
            raise ValueError('expected exactly the known unsupported per-pin transition constraint')
        adapted_body = out/'path_diagnostic.sdc'
        adapted_body.write_text(body.replace(line, '# Explicit path diagnostic omission: '+line))
        read_sdc = out/'post_cts.tcl'
        read_sdc.write_text(sdc.read_text().replace(str(sdc_body), str(adapted_body)))
        constraint_adapter = {'omitted_command': line,
                              'reason': 'OpenSTA STA-0100 rejects Pin objects for set_max_transition',
                              'scope': 'Arrival/required-time diagnostic only; no DRV acceptance',
                              'original_sha256': sha(sdc_body),
                              'adapted_body_sha256': sha(adapted_body),
                              'adapted_wrapper_sha256': sha(read_sdc)}
    if args.escape_spef_scalar:
        read_spef = out/spef.name
        name_adapter = escape_scalars(spef, net, args.escape_spef_scalar, read_spef)
    commands = ['read_lef '+quoted(v) for v in lefs]
    commands += ['read_liberty '+quoted(v) for v in libs]
    commands += ['read_verilog '+quoted(net), 'link_design '+quoted(top),
                 'read_spef '+quoted(read_spef), 'source '+quoted(read_sdc)]
    for option, names, selector in [('to', args.to_pin, 'get_pins'),
                                    ('to', args.to_port, 'get_ports'),
                                    ('from', args.from_port, 'get_ports')]:
        for i, name in enumerate(names):
            commands += [f'set target [{selector} {quoted(name)}]',
                         f'if {{[llength $target] != 1}} {{error "target count is not one: {option} {i}"}}',
                         f'puts "DIAGNOSTIC_PATH {option} {i}"',
                         f'report_checks -{option} $target -path_delay min_max -format full_clock_expanded -fields {{slew cap fanout}} -digits 9']
    if args.report_worst_paths:
        commands += ['puts "DIAGNOSTIC_WORST_PATHS"',
                     'report_checks -path_delay min_max -group_path_count 2 -format full_clock_expanded -fields {slew cap fanout} -digits 9']
    commands += ['report_check_types -min_delay -max_delay -max_slew -max_capacitance -max_fanout -violators -digits 9',
                 'report_worst_slack -min -digits 9', 'report_worst_slack -max -digits 9', 'exit']
    script = out/'run.tcl'
    script.write_text('\n'.join(commands)+'\n')
    binary = args.openroad.resolve()
    argv = ['taskset', '-c', args.cpus, str(binary), '-exit', str(script)]
    paths = [manifest, ws/'config/db_ecc.json', ws/'config/sta_ecc.json', net, spef, sdc, sdc_body, *libs, *lefs, binary, script]
    record = {'scope': __doc__.strip(), 'source_sha': inputs['source_sha'],
              'script_sha256': sha(Path(__file__)), 'corner': args.corner,
              'netlist_kind': args.netlist_kind,
              'spef_name_adapter': name_adapter,
              'constraint_adapter': constraint_adapter,
              'temperature': corner['temperature'], 'rc': args.rc,
              'inputs': {str(v): sha(v) for v in paths}, 'argv': argv,
              'tool_version': subprocess.check_output([str(binary), '-version'], text=True).strip()}
    record_path = out/'record.json'
    record_path.write_text(json.dumps(record, indent=2)+'\n')
    log = out/'run.log'
    with log.open('w') as f:
        run = subprocess.run(argv, stdout=f, stderr=subprocess.STDOUT)
    text = log.read_text()
    errors = [v for v in text.splitlines() if re.search(r'\[ERROR\b|^Error:|No paths found', v)]
    warnings = [v for v in text.splitlines() if '[WARNING' in v]
    record.update(exit_code=run.returncode, errors=errors, warnings=warnings,
                  log_sha256=sha(log), reported_worst_slacks=re.findall(r'^worst slack\s+(-?[\d.]+)', text, re.M),
                  acceptance='DIAGNOSTIC_ONLY; warnings and coverage require review')
    record_path.write_text(json.dumps(record, indent=2)+'\n')
    if run.returncode or errors or len(record['reported_worst_slacks']) != 2:
        raise SystemExit('STA diagnostic incomplete; see recorded errors')
    print(json.dumps({k: record[k] for k in ['corner', 'reported_worst_slacks', 'errors']}))


if __name__ == '__main__':
    main()
