#!/usr/bin/env python3
"""Fork only the power tail using a target-set-validated native SDC adaptation.

Upstream implementation/STA remain inherited observations, including failures.
The original workspace and its expensive/incomplete power attempt are retained.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

from campaign_status import process_snapshot, workspace_processes
from native_slew_patterns import native_pattern_slew, exported_slew_targets

ROOT = Path(__file__).resolve().parents[2]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    p.add_argument('--source-workspace', default='full')
    p.add_argument('--workspace', required=True)
    p.add_argument('--proof', type=Path, required=True)
    p.add_argument('--cpus', required=True)
    p.add_argument('--ecc', type=Path, default=ROOT/'.local/ecc_campaign/bin/ecc')
    a = p.parse_args()
    project = a.project.resolve(); source = project/a.source_workspace
    target = project/a.workspace
    if a.workspace in ['', '.', '..'] or Path(a.workspace).name != a.workspace or target.exists():
        raise ValueError('new simple workspace name required')
    processes, denied = process_snapshot()
    if denied or workspace_processes(project, source, processes):
        raise ValueError('source workspace must be verifiably idle')
    proof = a.proof.resolve(); control = json.loads(proof.read_text())
    if control.get('status') != 'COMPONENT_COMPLETED_WITH_EXACT_TARGET_PARITY' or control.get('engine') != 'power' or control.get('mode') != 'pattern':
        raise ValueError('completed power target-parity control required')
    for file, digest in control['inputs'].items():
        if sha(Path(file)) != digest:
            raise ValueError('control input changed: '+file)
    manifest = project/'inputs.json'; inputs = json.loads(manifest.read_text())
    body = source/'origin/minidemo_contract.sdc'
    if control['inputs'].get(str(manifest)) != sha(manifest) or control['inputs'].get(str(body)) != sha(body):
        raise ValueError('control belongs to a different source contract')
    if sha(body) != inputs['mapped_constraint_sha256']:
        raise ValueError('original frozen SDC changed')
    export = proof.parent/'loaded.sdc'; targets = proof.parent/'expected_pins.txt'
    parity = control['exact_target_parity']
    if sha(export) != parity['exported_sha256'] or sha(targets) != parity['expected_sha256']:
        raise ValueError('target-parity evidence changed')
    if exported_slew_targets(export.read_text()) != set(targets.read_text().splitlines()):
        raise ValueError('target-parity proof failed revalidation')
    name = tomllib.loads((project/'ecc.toml').read_text())['design']['name']
    layout = source/'13_filler_ecc/output'/(name+'_filler.def.gz')
    if control['inputs'].get(str(layout)) != sha(layout):
        raise ValueError('power proof belongs to a different routed design')
    flow = json.loads((source/'home/flow.json').read_text())
    states = {s['name']: s['state'] for s in flow['steps']}
    for step in ['routing', 'filler', 'rcx', 'sta']:
        if states[step] != 'Success':
            raise ValueError('upstream execution incomplete: '+step)
    expected = native_pattern_slew(body.read_text())
    if expected != (proof.parent/'constraints.sdc').read_text():
        raise ValueError('candidate differs from validated adaptation')
    out = project/'experiments'/a.workspace; out.mkdir(parents=True, exist_ok=False)
    record = {'scope': __doc__, 'script_sha256': sha(Path(__file__)),
              'source_sha': inputs['source_sha'], 'input_manifest_sha256': sha(manifest),
              'proof': {'path': str(proof), 'sha256': sha(proof)},
              'original_sdc_sha256': sha(body), 'layout_sha256': sha(layout),
              'inherited_sta_quality': json.loads((source/'19_sta_ecc/analysis/qor_summary.json').read_text())['quality_status'],
              'status': 'FORK_PENDING'}
    record_path = out/'adapter.json'
    def save():
        record_path.write_text(json.dumps(record, indent=2)+'\n')
    save()
    command = [str(a.ecc.resolve()), 'workspace', 'fork', a.source_workspace, a.workspace,
               '--from', 'power_analysis', '--project', str(project), '--plain']
    with (out/'fork.log').open('w') as log:
        run = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT)
    record['fork'] = {'argv': command, 'exit_code': run.returncode, 'log_sha256': sha(out/'fork.log')}; save()
    if run.returncode:
        raise RuntimeError('native fork failed')
    destination = target/'origin/minidemo_contract.sdc'
    if sha(destination) != sha(body):
        raise ValueError('forked source contract differs')
    adapter_path = target/'minidemo_workspace_adapter.json'
    adapter = json.loads(adapter_path.read_text())
    if adapter['sdc_sha256'] != sha(body):
        raise ValueError('forked SDC adapter differs')
    shutil.copy2(adapter_path, out/'original_workspace_adapter.json')
    shutil.copy2(destination, out/'original_contract.sdc')
    destination.write_text(expected)
    adapter.update(path=str(destination), sdc_sha256=sha(destination),
                   native_pattern_power_tail={'original_sha256': sha(body),
                      'proof_sha256': sha(proof), 'helper_sha256': sha(ROOT/'backend/ecc/native_slew_patterns.py'),
                      'scope': 'Effective slew targets preserved; only power and downstream tail rerun. Upstream STA is inherited, with its failures.'})
    adapter_path.write_text(json.dumps(adapter, indent=2)+'\n')
    if sha(body) != record['original_sdc_sha256'] or sha(layout) != record['layout_sha256']:
        raise ValueError('original workspace changed')
    record.update(status='ADAPTED_PENDING_NATIVE_FLOW', adapted_sdc_sha256=sha(destination),
                  workspace_adapter_sha256=sha(adapter_path)); save()
    command = [sys.executable, '-u', str(ROOT/'backend/ecc/run_case.py'), str(project),
               '--workspace', a.workspace, '--resume', '--cpus', a.cpus, '--ecc', str(a.ecc.resolve())]
    with (out/'implementation.log').open('w') as log:
        run = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT)
    record.update(status='EVALUATED_REQUIRES_GATE_REVIEW', run_argv=command, run_exit_code=run.returncode,
                  implementation_log_sha256=sha(out/'implementation.log')); save()


if __name__ == '__main__':
    main()
