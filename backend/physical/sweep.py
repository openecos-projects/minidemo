#!/usr/bin/env python3
"""Reload routed geometry and estimated SPEF, then sweep related SYS/SPI clocks."""
import argparse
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
    subprocess.run([sys.executable, ROOT / 'backend/physical/audit.py', '--tag', args.tag], check=True)
    out = parent / 'sweep'
    out.mkdir(exist_ok=True)
    original = parent / 'global_default.spef'
    spef = original.read_text()
    assert '*DELIMITER :' in spef
    # This pinned OpenROAD exporter writes instance/pin even though it declares
    # ':' as the pin delimiter. Correct only the serialized pin separator;
    # preserve every R/C value and retain the original file for comparison.
    spef, converted = re.subn(r'(?<=\S)/([A-Za-z_][\w]*(?:\[\d+\])?)(?=\s)', r':\1', spef)
    portable = out / 'portable.spef'
    portable.write_text(spef)
    inputs = [Path(__file__).resolve(), ROOT / 'backend/physical/audit.py',
              parent / 'inputs.json', parent / 'results.json', parent / 'config.tcl',
              parent / 'global.odb', original, portable, Path(tool('openroad'))]
    hashes = {str(p): sha(p) for p in inputs}

    def case(period):
        config = out / f'{period:g}.tcl'
        config.write_text(f'''source {{{parent / 'config.tcl'}}}
read_liberty $STD_LIB
read_liberty $SRAM_LIB
read_liberty $ROM_LIB
read_db $OUT/global.odb
set SYS_PERIOD_NS {period}
source $SDC
set_propagated_clock [all_clocks]
read_spef {{{portable}}}
report_worst_slack -max -digits 4
report_worst_slack -min -digits 4
report_check_types -max_delay -min_delay -recovery -removal -max_fanout -max_slew -max_capacitance -min_pulse_width -min_period -violators -digits 4
exit
''')
        cpus = ','.join(map(str, sorted(os.sched_getaffinity(0))[:8]))
        result = subprocess.run(['taskset', '-c', cpus, tool('openroad'), '-threads', '2', '-exit', str(config)],
                                capture_output=True, text=True, timeout=240)
        text = result.stdout + result.stderr
        log = config.with_suffix('.log')
        log.write_text(text)
        assert result.returncode == 0 and not re.search(r'WARNING|ERROR|Error:', text), text[-2000:]
        slacks = re.findall(r'^worst slack\s+(-?[\d.]+)', text, re.M)
        assert len(slacks) == 2
        return dict(period_ns=period, setup_ns=float(slacks[0]), hold_ns=float(slacks[1]),
                    violations=text.count('(VIOLATED)'), config_sha256=sha(config), log_sha256=sha(log))

    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        rows = list(pool.map(case, [10., 8., 6.666667]))
    assert hashes == {str(p): sha(p) for p in inputs}
    passed = all(r['setup_ns'] >= 0 and r['hold_ns'] >= .025 and r['violations'] == 0 for r in rows)
    report = dict(status='PASS_ESTIMATED_SPEF_SWEEP' if passed else 'NOT_CLOSED', inputs=hashes,
                  converted_pin_separators=converted, views=rows,
                  scope='Same TT internal-SoC physical implementation, reloaded estimated SPEF; '
                        'all clocks propagated; no IO-ring, extracted-RC or OCV signoff')
    (out / 'results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(report['status'], rows)
    if not passed:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
