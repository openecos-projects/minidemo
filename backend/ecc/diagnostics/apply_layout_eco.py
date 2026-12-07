#!/usr/bin/env python3
"""Apply an audited, single-net routing edit in a fork and rerun signoff checks.

Only the recorded routed geometry may change. Preserve the independent
reference netlist, every electrical endpoint, and the original workspace.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import tomllib

ROOT = Path(__file__).resolve().parents[3]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    p.add_argument('--source-workspace', default='full')
    p.add_argument('--workspace', required=True)
    p.add_argument('--candidate', type=Path, required=True)
    p.add_argument('--cpus', required=True)
    p.add_argument('--wait-idle', action='store_true')
    p.add_argument('--ecc', type=Path, default=ROOT / '.local/ecc_campaign/bin/ecc')
    args = p.parse_args()
    project = args.project.resolve()
    source = project / args.source_workspace
    proposal = json.loads(args.candidate.read_text())
    candidate = ROOT / proposal['output_def']
    name = tomllib.loads((project / 'ecc.toml').read_text())['design']['name']
    relative = Path('13_filler_ecc/output') / (name + '_filler.def.gz')
    original = source / relative
    netlist = original.with_name(name + '_filler.v.gz')
    original_sha, netlist_sha = sha(original), sha(netlist)
    if original_sha != proposal['input_sha256'] or sha(candidate) != proposal['output_sha256']:
        raise ValueError('ECO inputs differ from the recorded candidate')
    text = gzip.open(original, 'rt').read()
    changed = gzip.open(candidate, 'rt').read()
    before, after = proposal['before'], proposal['after']
    expected_header = '- ' + proposal['net'] + ' '
    if not before.startswith(expected_header) or not after.startswith(expected_header):
        raise ValueError('ECO is not the intended net')
    if before.split('+ ROUTED')[0] != after.split('+ ROUTED')[0]:
        raise ValueError('ECO changes electrical endpoints')
    if before.count(';') != 1 or after.count(';') != 1 or text.count(before) != 1:
        raise ValueError('ECO must change exactly one complete net statement')
    expected, count = re.subn(r'(?<!\d)' + str(proposal['old_y_dbu']) + r'(?!\d)',
                              str(proposal['new_y_dbu']), before)
    if expected != after or count != proposal['changed_coordinates']:
        raise ValueError('ECO differs from the recorded coordinate transformation')
    if text.replace(before, after, 1) != changed:
        raise ValueError('ECO changes unrelated layout content')
    drc_path = args.candidate.parent / 'original-lef-drc/result.json'
    drc = json.loads(drc_path.read_text())
    if drc['input_def_sha256'] != sha(candidate) or drc['violation_count'] != 0:
        raise ValueError('candidate must first pass independent original-LEF DRC')
    out = project / 'experiments' / args.workspace
    out.mkdir(parents=True, exist_ok=False)
    record = {'scope': 'single-net physical ECO; all downstream checks must rerun',
              'script_sha256': sha(Path(__file__)), 'candidate_record_sha256': sha(args.candidate),
              'candidate_drc_sha256': sha(drc_path), 'original_def_sha256': original_sha,
              'reference_netlist_sha256': netlist_sha, 'source_workspace': args.source_workspace,
              'candidate_def_sha256': sha(candidate), 'status': 'WAITING_FOR_SOURCE'}
    (out / 'adapter.json').write_text(json.dumps(record, indent=2) + '\n')
    while True:
        flow = json.loads((source / 'home/flow.json').read_text())
        if not any(s['state'] == 'Ongoing' for s in flow['steps']):
            break
        if not args.wait_idle:
            raise RuntimeError('source workspace is active; use --wait-idle')
        time.sleep(20)
    command = [str(args.ecc.resolve()), 'workspace', 'fork', args.source_workspace,
               args.workspace, '--from', 'lvs', '--project', str(project), '--plain']
    with (out / 'fork.log').open('w') as log:
        proc = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT)
    record['fork'] = {'argv': command, 'returncode': proc.returncode, 'log_sha256': sha(out / 'fork.log')}
    if proc.returncode:
        raise RuntimeError('workspace fork failed')
    target = project / args.workspace / relative
    if sha(target) != original_sha:
        raise ValueError('fork does not contain the verified original layout')
    temporary = target.with_suffix('.eco.tmp')
    temporary.write_bytes(candidate.read_bytes())
    temporary.replace(target)
    if sha(original) != original_sha or sha(netlist) != netlist_sha:
        raise ValueError('original workspace was changed')
    copied_netlist = target.with_name(name + '_filler.v.gz')
    if sha(copied_netlist) != netlist_sha:
        raise ValueError('independent functional reference changed')
    record.update(status='APPLIED_CHECKS_PENDING', baseline_preserved=True,
                  reference_netlist_changed=False, derived_def_sha256=sha(target))
    (out / 'adapter.json').write_text(json.dumps(record, indent=2) + '\n')
    command = [sys.executable, '-u', str(ROOT / 'backend/ecc/run_case.py'), str(project),
               '--workspace', args.workspace, '--resume', '--cpus', args.cpus, '--ecc', str(args.ecc.resolve())]
    print('ECO applied; rerunning independent downstream checks', flush=True)
    raise SystemExit(subprocess.call(command))


if __name__ == '__main__':
    main()
