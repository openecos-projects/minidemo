#!/usr/bin/env python3
"""Audit a source-bound OpenROAD trial; never equate flow completion to signoff."""
import argparse
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--tag', required=True)
    args = parser.parse_args()
    assert re.fullmatch(r'[A-Za-z0-9_-]+', args.tag)
    out = ROOT / 'build/physical' / args.tag
    inputs = json.loads((out / 'inputs.json').read_text())
    result = json.loads((out / 'results.json').read_text())
    assert result['inputs_sha256'] == sha(out / 'inputs.json')
    assert result['log_sha256'] == sha(out / 'flow.log')
    for paths in [inputs['inputs'], inputs['soc_sources']]:
        for name, digest in paths.items():
            path = Path(name)
            assert sha(path if path.is_absolute() else ROOT / path) == digest, name
    for name, digest in result['artifacts'].items():
        assert sha(out / name) == digest, name
    for name, key in [('input.v', 'netlist_sha256'), ('rc.tcl', 'rc_sha256'),
                      ('tech.lef', 'adapted_tech_sha256'), ('config.tcl', 'config_sha256')]:
        assert sha(out / name) == inputs[key], name
    log = (out / 'flow.log').read_text()
    assert 'MEMORY_MACROS SRAM=32 ROM=1' in log
    stages = {}
    for stage in ['PLACED', 'CTS', 'GLOBAL']:
        match = re.search(stage + r'_TIMING\n(.*?)(?=\n(?:PLACED|CTS|GLOBAL)_TIMING|\Z)', log, re.S)
        if match:
            slacks = re.findall(r'^worst slack\s+(-?[\d.]+)', match[1], re.M)
            if len(slacks) >= 2:
                stages[stage.lower()] = dict(setup_ns=float(slacks[0]), hold_ns=float(slacks[1]))
    congestion = re.findall(r'^Total\s+\d+\s+\d+\s+[\d.]+%\s+\d+\s*/\s*\d+\s*/\s*(\d+)', log, re.M)
    overflow = int(congestion[-1]) if congestion else None
    cts_text = log.split('CTS_TIMING\n')[-1].split('GLOBAL_TIMING\n')[0] if 'CTS_TIMING\n' in log else ''
    cts_rules = out / 'cts_rules.rpt'
    cts_violations = cts_rules.read_text().count('(VIOLATED)') if cts_rules.exists() else None
    if cts_rules.exists():
        assert cts_rules.read_text().strip() in cts_text
    global_text = log.split('GLOBAL_TIMING\n')[-1] if 'GLOBAL_TIMING\n' in log else ''
    violations = len(re.findall(r'\(VIOLATED\)', global_text))
    timing_warnings = [line for line in global_text.splitlines() if 'WARNING STA-' in line or 'ERROR' in line]
    complete = result['status'] == 'COMPLETE' and 'PHYSICAL_GLOBAL_COMPLETE' in log
    timing_ok = 'global' in stages and all(v >= 0 for v in stages['global'].values())
    passed = complete and overflow == 0 and timing_ok and violations == 0 and cts_violations == 0 and not timing_warnings
    report = dict(status='PASS_GLOBAL_TRIAL' if passed else 'NOT_CLOSED',
                  flow_complete=complete, stages=stages, cts_rule_violations=cts_violations, global_overflow=overflow,
                  global_reported_violations=violations, global_timing_warnings=timing_warnings, period_ns=inputs['period_ns'],
                  inputs_sha256=sha(out / 'inputs.json'), results_sha256=sha(out / 'results.json'),
                  validator_sha256=sha(__file__),
                  scope='Internal SoC TT trial with estimated routing RC and existing SDC; '
                        'not DRC/LVS, PG, IO-ring, OCV, extracted-RC or logical-equivalence signoff')
    (out / 'acceptance.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    if not passed:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
