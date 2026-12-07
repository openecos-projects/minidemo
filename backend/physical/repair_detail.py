#!/usr/bin/env python3
"""Incremental geometry repair; preserve parent evidence and global RC estimate."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from audit import ROOT, sha

sys.path.insert(0, str(ROOT / 'tools'))
from project_env import tool


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--parent', required=True)
    parser.add_argument('--tag', required=True)
    parser.add_argument('--iterations', type=int, default=12)
    parser.add_argument('--drc', type=Path, help='Independent DRC report: rip up only implicated nets')
    args = parser.parse_args()
    assert all(re.fullmatch(r'[A-Za-z0-9_-]+', x) for x in [args.parent, args.tag])
    assert 1 <= args.iterations <= 64
    parent = ROOT / 'build/physical' / args.parent
    out = ROOT / 'build/physical' / args.tag
    prior = json.loads((parent / 'inputs.json').read_text())
    results = json.loads((parent / 'results.json').read_text())
    assert results['completed']
    assert results['inputs_sha256'] == sha(parent / 'inputs.json')
    assert results['log_sha256'] == sha(parent / 'flow.log')
    for name, digest in results['artifacts'].items():
        assert sha(parent / name) == digest, name
    for mapping in [prior['inputs'], prior['parent_inputs']['inputs'], prior['parent_inputs']['soc_sources']]:
        for name, digest in mapping.items():
            path = Path(name)
            assert sha(path if path.is_absolute() else ROOT / path) == digest, name
    assert not out.exists()
    out.mkdir()
    for name in ['pre_detail.odb', 'route_estimate_default.spef']:
        shutil.copy2(parent / name, out / name)
    flow = ROOT / 'backend/physical/repair_detail.tcl'
    inputs = [Path(__file__).resolve(), flow, parent / 'inputs.json', parent / 'results.json',
              parent / 'routed.odb', parent / 'routed.v', parent / 'config.tcl',
              out / 'pre_detail.odb', out / 'route_estimate_default.spef']
    if args.drc:
        inputs.append(args.drc.resolve())
    hashes = {str(p): sha(p) for p in inputs}
    shutil.copy2(flow, out / 'executed_flow.tcl')
    shutil.copy2(Path(__file__).resolve(), out / 'executed_runner.py')
    config = out / 'config.tcl'
    config.write_text(f'source {{{parent}/config.tcl}}\nset PARENT {{{parent}}}\nset OUT {{{out}}}\nset ITERATIONS {args.iterations}\n')
    with config.open('a') as stream:
        stream.write(f'set DRC_REPORT {{{args.drc.resolve() if args.drc else ""}}}\n')
    record = dict(inputs=hashes, parent_inputs=prior['parent_inputs'],
                  tool_sha256=sha(tool('openroad')), config_sha256=sha(config), iterations=args.iterations)
    (out / 'inputs.json').write_text(json.dumps(record, indent=2) + '\n')
    available = sorted(os.sched_getaffinity(0))
    selected = available[64:96] if len(available) >= 96 else available[:32]
    cpus = ','.join(map(str, selected))
    env = dict(os.environ, DETAIL_CONFIG=str(config), OMP_NUM_THREADS='32', OPENBLAS_NUM_THREADS='1')
    with (out / 'flow.log').open('w') as log:
        result = subprocess.run(['taskset', '-c', cpus, tool('openroad'), '-threads', '32', '-exit', str(flow)],
                                env=env, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    assert hashes == {str(p): sha(p) for p in inputs}
    log = (out / 'flow.log').read_text()
    done = result.returncode == 0 and 'DETAIL_COMPLETE' in log and not re.search(r'\bERROR\b|Error:', log)
    drc = out / 'drc.rpt'
    count = drc.read_text().count('violation type:') if drc.exists() else None
    report = dict(status='DRC_CLEAN' if done and count == 0 else 'NOT_CLOSED',
                  completed=done, returncode=result.returncode, drc_count=count,
                  inputs_sha256=sha(out / 'inputs.json'), log_sha256=sha(out / 'flow.log'),
                  artifacts={p.name: sha(p) for p in out.iterdir() if p.suffix in ['.odb', '.def', '.v', '.rpt', '.spef', '.tcl', '.py']},
                  scope='Incremental internal SoC signal geometry repair; no extraction or foundry/PG/IO signoff')
    (out / 'results.json').write_text(json.dumps(report, indent=2) + '\n')
    print(report['status'], count)
    if report['status'] != 'DRC_CLEAN':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
