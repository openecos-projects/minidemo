#!/usr/bin/env python3
"""Reload detailed geometry, check routing, and run STA without extraction.

STA uses the saved pre-detail global-route RC estimate. The optional RC scale
is a sensitivity test, not a certified upper bound on detailed-route parasitics.
"""
import argparse
import collections
import concurrent.futures
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from audit import ROOT, sha

sys.path.insert(0, str(ROOT / 'tools'))
from project_env import tool


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--tag', required=True)
    args = parser.parse_args()
    assert re.fullmatch(r'[A-Za-z0-9_-]+', args.tag)
    parent = ROOT / 'build/physical' / args.tag
    prior = json.loads((parent / 'results.json').read_text())
    assert prior['completed'], 'Detailed routing must finish first'
    assert prior['inputs_sha256'] == sha(parent / 'inputs.json')
    assert prior['log_sha256'] == sha(parent / 'flow.log')
    for name, digest in prior['artifacts'].items():
        assert sha(parent / name) == digest, name
    bound = json.loads((parent / 'inputs.json').read_text())
    assert bound['tool_sha256'] == sha(tool('openroad')), 'Use the routed tool build'
    for mapping in [bound['inputs'], bound['parent_inputs']['inputs'],
                    bound['parent_inputs']['soc_sources']]:
        for name, digest in mapping.items():
            path = Path(name)
            assert sha(path if path.is_absolute() else ROOT / path) == digest, name
    out = parent / 'post_route'
    assert not out.exists(), 'Preserve previous evidence'
    out.mkdir()
    original = parent / 'route_estimate_default.spef'
    raw = original.read_text()
    assert '*DELIMITER :' in raw
    raw, converted = re.subn(r'(?<=\S)/([A-Za-z_][\w]*(?:\[\d+\])?)(?=\s)', r':\1', raw)
    inputs = [Path(__file__).resolve(), parent / 'config.tcl', parent / 'inputs.json',
              parent / 'results.json', parent / 'routed.odb', parent / 'routed.v', parent / 'pre_detail.odb',
              original, Path(tool('openroad'))]
    hashes = {str(p): sha(p) for p in inputs}
    cpus = ','.join(map(str, sorted(os.sched_getaffinity(0))[:8]))

    def run(script, name):
        config = out / (name + '.tcl')
        config.write_text(script)
        r = subprocess.run(['taskset', '-c', cpus, tool('openroad'), '-threads', '8' if name == 'geometry' else '2',
                            '-exit', str(config)], capture_output=True, text=True, timeout=600)
        log = out / (name + '.log')
        log.write_text(r.stdout + r.stderr)
        assert r.returncode == 0 and not re.search(r'\bERROR\b|Error:', log.read_text()), log
        return log, config

    base = f'''source {{{parent / 'config.tcl'}}}
read_liberty $STD_LIB
read_liberty $SRAM_LIB
read_liberty $ROM_LIB
read_db {{{parent / 'routed.odb'}}}
'''
    negative_log, _ = run(base.replace(str(parent / 'routed.odb'), str(parent / 'pre_detail.odb')) + '''
puts "UNROUTED_NEGATIVE [design_is_routed]"
exit
''', 'unrouted_negative')
    assert 'UNROUTED_NEGATIVE 0' in negative_log.read_text(), 'Unrouted negative control failed'
    log, config = run(base + f'''
puts "ROUTED_COMPLETE [design_is_routed -verbose]"
puts "INSTANCE_COUNT [llength [[ord::get_db_block] getInsts]]"
report_design_area
set unrouted_required 0
set unused 0
set wired 0
foreach net [[ord::get_db_block] getNets] {{
 if {{[$net getWire] eq "NULL"}} {{
  set pins [expr {{[llength [$net getITerms]] + [llength [$net getBTerms]]}}]
  if {{$pins>1}} {{puts "UNWIRED_REQUIRED [$net getName]"; incr unrouted_required}} else {{puts "UNWIRED_SAFE [$net getName]"; incr unused}}
 }} else {{incr wired}}
}}
puts "NET_COUNTS $wired $unused $unrouted_required"
report_wire_length -net * -detailed_route -file {{{out / 'wire_length.csv'}}}
drt::check_drc -output_file {{{out / 'drc.rpt'}}}
exit
''', 'geometry')
    geometry = log.read_text()
    geometry_warnings = [s for s in geometry.splitlines() if 'WARNING' in s]
    safe_unwired = set(re.findall(r'^UNWIRED_SAFE (.*)$', geometry, re.M))
    def expected_warning(line):
        if re.search(r'WARNING DRT-(0349|0160)\]', line):
            return True
        match = re.search(r'WARNING GRT-0239\] Net (.*) does not have detailed route\.', line)
        return bool(match and match[1] in safe_unwired)
    unexpected_warnings = [s for s in geometry_warnings
                           if not expected_warning(s)]
    net_counts = re.search(r'^NET_COUNTS (\d+) (\d+) (\d+)$', geometry, re.M)
    assert net_counts
    wired, unused, missing = map(int, net_counts.groups())
    routed = 'ROUTED_COMPLETE 1' in geometry
    drc_text = (out / 'drc.rpt').read_text()
    assert not drc_text.strip() or 'violation type:' in drc_text, 'Unknown DRC report format'
    drc = drc_text.count('violation type:')
    drc_types = dict(collections.Counter(re.findall(r'violation type:\s*([^\n]+)', drc_text)))
    lengths = [float(line.split()[-2]) for line in (out / 'wire_length.csv').read_text().splitlines()
               if line.startswith('drt: ')]
    assert len(lengths) == wired
    instances = int(re.search(r'INSTANCE_COUNT (\d+)', geometry)[1])
    area = float(re.search(r'Design area ([\d.]+) u\^2', geometry)[1])

    spefs = {}
    for scale in [1., 1.25]:
        lines, section = [], None
        for line in raw.splitlines():
            if line.startswith('*D_NET '):
                fields = line.split(); fields[-1] = f'{float(fields[-1]) * scale:.10g}'
                line = ' '.join(fields)
            if line in ['*CAP', '*RES', '*CONN', '*END']:
                section = line
            elif section in ['*CAP', '*RES'] and line and not line.startswith('*'):
                fields = line.split(); fields[-1] = f'{float(fields[-1]) * scale:.10g}'
                line = ' '.join(fields)
            lines.append(line)
        path = out / f'global_estimate_rc{scale:g}.spef'
        path.write_text('\n'.join(lines) + '\n')
        spefs[scale] = path

    def case(spec):
        period, scale = spec
        log, config = run(base + f'''
set SYS_PERIOD_NS {period}
source $SDC
set_propagated_clock [all_clocks]
read_spef {{{spefs[scale]}}}
report_worst_slack -max -digits 4
report_worst_slack -min -digits 4
report_check_types -max_delay -min_delay -recovery -removal -max_fanout -max_slew -max_capacitance -min_pulse_width -min_period -violators -digits 4
report_checks -path_delay min_max -group_count 5 -digits 4
exit
''', f'sta_{period:g}_rc{scale:g}')
        text = log.read_text()
        assert 'WARNING' not in text, log
        slacks = re.findall(r'^worst slack\s+(-?[\d.]+)', text, re.M)
        assert len(slacks) == 2, log
        return dict(period_ns=period, rc_scale=scale, setup_ns=float(slacks[0]),
                    hold_ns=float(slacks[1]), violations=text.count('(VIOLATED)'),
                    log_sha256=sha(log), config_sha256=sha(config))

    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(case, [(p, s) for s in spefs for p in [10., 8., 6.666667]]))
    assert hashes == {str(p): sha(p) for p in inputs}
    nominal = [r for r in rows if r['rc_scale'] == 1.]
    passed = routed and missing == 0 and drc == 0 and not unexpected_warnings and all(r['setup_ns'] >= 0 and r['hold_ns'] >= 0 and r['violations'] == 0 for r in nominal)
    result = dict(status='PASS_ESTIMATED_POST_ROUTE' if passed else 'NOT_CLOSED',
                  inputs=hashes, routed=routed, unrouted_negative_rejected=True,
                  wired_nets=wired, unused_nets=unused, missing_required_nets=missing,
                  physical_instances=instances, reported_area_um2=area, detailed_wire_length_um=sum(lengths),
                  drc_count=drc, drc_types=drc_types, views=rows,
                  converted_pin_separators=converted,
                  geometry_warnings=geometry_warnings, unexpected_geometry_warnings=unexpected_warnings,
                  artifacts={p.name: sha(p) for p in out.iterdir() if p.is_file()},
                  scope='Reloaded detailed-route ODB; STA uses pre-detail global-route RC estimates, '
                        'not detailed-wire RC, no extraction. 1.25x R/C is sensitivity only. '
                        'Internal SoC TT; supported LEF signal DRC only, not foundry/PG/IO/OCV signoff.')
    (out / 'results.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({k: v for k, v in result.items() if k not in ['inputs', 'artifacts']}, indent=2))
    if not passed:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
