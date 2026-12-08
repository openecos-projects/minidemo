#!/usr/bin/env python3
"""Run an IO design through audited PAD insertion and the complete ECC flow.

The first workspace ends at floorplan. An isolated workspace receives released
physical bonding PADs and continues through every remaining implementation and
signoff stage. Missing foundry inputs remain explicit coverage limitations.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    p.add_argument('--cpus', required=True)
    p.add_argument('--tool-python', type=Path, required=True)
    p.add_argument('--tool-internal', type=Path, required=True)
    p.add_argument('--ecc', type=Path, default=ROOT/'.local/ecc_campaign/bin/ecc')
    p.add_argument('--resume-after-interruption', action='store_true',
                   help='Resume an interrupted bonded implementation after validating its completed PAD handoff')
    args = p.parse_args()
    project = args.project.resolve()
    manifest = project/'inputs.json'
    inputs = json.loads(manifest.read_text())
    if inputs.get('io_count_expected', 0) <= 0:
        raise ValueError('prepared project has no IO boundary')
    if not args.resume_after_interruption and ((project/'full').exists() or (project/'bonded').exists()):
        raise ValueError('use a fresh prepared project; refusing to replace an existing workspace')
    out = project/'bonded_flow'
    if args.resume_after_interruption:
        old = json.loads((out/'record.json').read_text())
        if old['input_manifest_sha256'] != sha(manifest) or old['source_sha'] != inputs['source_sha']:
            raise ValueError('interrupted run inputs changed')
        completed = {c['label']: c for c in old['commands']}
        for label in ['floorplan', 'propose_pads', 'insert_pads']:
            c = completed.get(label)
            if not c or c['exit_code'] or sha(out/(label+'.log')) != c['log_sha256']:
                raise ValueError('PAD handoff incomplete or changed: '+label)
        if not (project/'bonded/home/flow.json').is_file():
            raise ValueError('missing bonded workspace')
        # Never trust an Ongoing state alone. Reject a competing live command;
        # the native workspace lock supplies the final concurrency guard.
        for entry in Path('/proc').iterdir():
            if not entry.name.isdigit() or int(entry.name) == __import__('os').getpid():
                continue
            try:
                argv = (entry/'cmdline').read_bytes().split(b'\0')
            except OSError:
                continue
            if any(str(project).encode() == arg for arg in argv):
                if any(Path(arg.decode(errors='replace')).name in ['ecc', 'run_case.py', 'run_bonded_case.py'] for arg in argv[:3]):
                    raise RuntimeError('live competing command: '+entry.name)
        snapshot = out/'interruptions'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        snapshot.mkdir(parents=True, exist_ok=False)
        for f in out.glob('*'):
            if f.is_file():
                shutil.copy2(f, snapshot/f.name)
        ws = project/'bonded'
        for relative in ['home/flow.json', 'home/params.toml']:
            dst = snapshot/'workspace'/relative
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ws/relative, dst)
        flow = json.loads((ws/'home/flow.json').read_text())
        for step in flow['steps']:
            if step['state'] != 'Ongoing':
                continue
            for directory in ws.glob('*_'+step['name']+'_*'):
                for name in ['log', 'script', 'config', 'feature', 'analysis']:
                    if (directory/name).exists():
                        shutil.copytree(directory/name, snapshot/'workspace'/directory.name/name)
                for f in directory.glob('*.json'):
                    dst = snapshot/'workspace'/directory.name/f.name
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, dst)
        previous = {'snapshot': str(snapshot.relative_to(ROOT)), 'record_sha256': sha(snapshot/'record.json')}
    else:
        out.mkdir(exist_ok=False)
        previous = None
    record_path = out/'record.json'
    record = {'scope': inputs['design_boundary'], 'source_sha': inputs['source_sha'],
              'input_manifest_sha256': sha(manifest), 'script_sha256': sha(Path(__file__)),
              'started_utc': datetime.now(timezone.utc).isoformat(), 'commands': [],
              'status': 'RUNNING_NOT_ACCEPTED'}
    if previous:
        record['resumed_interruption'] = previous
        record['commands'] = [completed[k] for k in ['floorplan', 'propose_pads', 'insert_pads']]

    def save():
        record_path.write_text(json.dumps(record, indent=2)+'\n')

    def call(label, command):
        print(label+': '+str(project), flush=True)
        log = out/(label+'.log')
        with log.open('w') as f:
            result = subprocess.run(command, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
        record['commands'].append({'label': label, 'argv': command,
                                   'exit_code': result.returncode, 'log_sha256': sha(log)})
        save()
        if result.returncode:
            raise RuntimeError(label+' failed; see recorded log')

    runner = [sys.executable, '-u', str(ROOT/'backend/ecc/run_case.py'), str(project),
              '--cpus', args.cpus, '--ecc', str(args.ecc.resolve())]
    native = [str(args.tool_python.resolve())]
    native_scope = ['--tool-internal', str(args.tool_internal.resolve())]
    save()
    try:
        if not args.resume_after_interruption:
            call('floorplan', runner+['--floorplan-only'])
        flow = json.loads((project/'full/home/flow.json').read_text())
        states = {s['name']: s['state'] for s in flow['steps']}
        if any(states.get(s) != 'Success' for s in ['synthesis', 'pre_floorplan', 'macro_placement', 'post_floorplan']):
            raise RuntimeError('floorplan checkpoint is incomplete')
        boundary = next(i for i, s in enumerate(flow['steps']) if s['name'] == 'post_floorplan')
        if any(s['state'] == 'Success' for s in flow['steps'][boundary+1:]):
            raise RuntimeError('bounded floorplan run unexpectedly executed downstream stages')
        connection = project/'full/04_post_floorplan_ecc/data/fp/pdn_generator/io_core_connect.rpt'
        if not connection.is_file() or 'Unresolved ports: 0\n' not in connection.read_text():
            raise RuntimeError('IO-to-core PG connectivity is not established')
        policy = json.loads((project/'full/config/floorplan_ecc.json').read_text())['pdn_generator']['io_core_connect']
        connected = re.search(r'^Connected ports: (\d+)$', connection.read_text(), re.M)
        if not connected or int(connected[1]) == 0 or not policy.get('enable') or not policy.get('fail_on_unresolved'):
            raise RuntimeError('strict IO-to-core PG checks are not enabled or cover no ports')
        record['io_core_connect_sha256'] = sha(connection)
        design = tomllib.loads((project/'ecc.toml').read_text())['design']['name']
        floorplan = project/'full/04_post_floorplan_ecc/output'/f'{design}_post_floorplan.def.gz'
        proposal = out/'pad_proposal'
        if not args.resume_after_interruption:
            call('propose_pads', native+[str(ROOT/'backend/ecc/diagnostics/propose_bondpads.py'),
                                    str(project), str(floorplan), *native_scope, '--output', str(proposal)])
            call('insert_pads', native+[str(ROOT/'backend/ecc/diagnostics/insert_bondpads.py'),
                                   str(project), '--source-workspace', 'full', '--workspace', 'bonded',
                                   '--proposal', str(proposal/'audit.json'), *native_scope,
                                   '--model-physical-pads', '--ecc', str(args.ecc.resolve())])
        call('implementation', runner+['--workspace', 'bonded', '--resume'])
        layout = project/'bonded/13_filler_ecc/output'/f'{design}_filler.def.gz'
        if layout.is_file():
            originals = [Path(v) for v in inputs['view_sha256']
                         if v.endswith('_ports.lef') and 'derived_views' not in v]
            if len(originals) != 1:
                raise ValueError('expected one frozen original macro view')
            check = out/'original_lef_drc'
            call('original_lef_drc', ['taskset', '-c', args.cpus, *native,
                                     str(ROOT/'backend/ecc/diagnostics/native_drc_check.py'),
                                     str(project), '--workspace', 'bonded', '--original-macro-lef',
                                     str(originals[0]), *native_scope, '--output', str(check)])
            result = json.loads((check/'result.json').read_text())
            record['original_lef_drc'] = {'violation_count': result['violation_count'],
                                           'result_sha256': sha(check/'result.json')}
        else:
            record['original_lef_drc'] = {'status': 'NOT_RUN_NO_ROUTED_LAYOUT'}
        record['status'] = 'EVALUATED_REQUIRES_GATE_AND_COVERAGE_REVIEW'
    except Exception as exc:
        record.update(status='INCOMPLETE', error=str(exc))
        raise
    finally:
        record['ended_utc'] = datetime.now(timezone.utc).isoformat()
        save()


if __name__ == '__main__':
    main()
