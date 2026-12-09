#!/usr/bin/env python3
"""Launch at most two ECC jobs with kernel-enforced memory/CPU limits.

The shared slice limits the whole campaign to 96 GiB (80 GiB reclaim threshold).
Each job, including all descendants, is limited to 48 GiB (40 GiB threshold),
2 GiB swap, affinity to at most 16 CPUs and 768 tasks. The slice allows 4 GiB
swap. CPU quota is also requested, but depends on host controller delegation.
Limits do not change design or signoff requirements. Resource failure is not
a design verdict and never triggers an automatic increase or restart.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
SLICE = 'minidemo_ecc.slice'
SLICE_TEXT = '''[Unit]
Description=Bounded minidemo ECC evaluation jobs
[Slice]
MemoryAccounting=yes
MemoryHigh=80G
MemoryMax=96G
MemorySwapMax=4G
CPUAccounting=yes
CPUQuota=3200%
TasksMax=2048
'''


def run(argv):
    return subprocess.run(argv, check=True, text=True, capture_output=True).stdout


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--name', required=True)
    p.add_argument('--cpus', required=True)
    p.add_argument('--output', required=True, type=Path)
    p.add_argument('command', nargs=argparse.REMAINDER)
    a = p.parse_args()
    if not re.fullmatch(r'[a-z0-9-]+', a.name):
        p.error('name must use lowercase letters, digits and hyphens')
    if not re.fullmatch(r'\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*', a.cpus):
        p.error('invalid CPU set')
    cpus = set()
    for item in a.cpus.split(','):
        ends = list(map(int, item.split('-')))
        lo, hi = ends[0], ends[-1]
        if hi < lo or hi - lo >= 16:
            p.error('CPU range must contain 1 to 16 CPUs')
        cpus.update(range(lo, hi + 1))
    if len(cpus) > 16:
        p.error('a job may use at most 16 CPUs')
    command = a.command[1:] if a.command[:1] == ['--'] else a.command
    if not command:
        p.error('missing command after --')
    out = (ROOT / a.output).resolve()
    local = ROOT / '.local/ecc_campaign'
    local.mkdir(parents=True, exist_ok=True)
    with (local / 'limited_launcher.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        config = Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config'))) / 'systemd/user' / SLICE
        config.parent.mkdir(parents=True, exist_ok=True)
        if config.exists() and config.read_text() != SLICE_TEXT:
            raise ValueError('existing campaign slice differs; review before changing limits')
        if not config.exists():
            config.write_text(SLICE_TEXT)
            run(['systemctl', '--user', 'daemon-reload'])
        units = json.loads(run(['systemctl', '--user', 'list-units', '--type=service',
                               '--state=active,activating,deactivating', '--output=json', '--no-pager']))
        active = [u['unit'] for u in units if u['unit'].startswith('minidemo-ecc-limited-')]
        if len(active) >= 2:
            raise RuntimeError('Two campaign jobs already active; wait for completion: ' + ', '.join(active))
        out.mkdir(parents=True, exist_ok=False)
        (out / 'launcher_snapshot.py').write_bytes(Path(__file__).read_bytes())
        unit = 'minidemo-ecc-limited-' + a.name
        argv = ['systemd-run', '--user', '--unit=' + unit, '--slice=' + SLICE,
                '--property=WorkingDirectory=' + str(ROOT),
                '--property=StandardOutput=append:' + str(out / 'service.log'),
                '--property=StandardError=inherit', '--property=MemoryAccounting=yes',
                '--property=MemoryHigh=40G', '--property=MemoryMax=48G',
                '--property=MemorySwapMax=2G', '--property=CPUAccounting=yes',
                '--property=CPUQuota=1600%', '--property=TasksMax=768',
                '--setenv=OMP_NUM_THREADS=16', '--setenv=OPENBLAS_NUM_THREADS=1',
                '--setenv=MKL_NUM_THREADS=16', '/usr/bin/taskset', '-c', a.cpus, *command]
        record = {'scope': __doc__, 'started_utc': datetime.now(timezone.utc).isoformat(),
                  'launcher_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  'slice_text': SLICE_TEXT, 'other_active_jobs': active, 'argv': argv}
        result = subprocess.run(argv, text=True, capture_output=True)
        record.update(launch_exit_code=result.returncode, stdout=result.stdout, stderr=result.stderr)
        if result.returncode == 0:
            props = ['MemoryHigh', 'MemoryMax', 'MemorySwapMax', 'TasksMax', 'ControlGroup', 'CPUQuotaPerSecUSec']
            for target in [SLICE, unit + '.service']:
                record[target] = run(['systemctl', '--user', 'show', target,
                                     *[v for name in props for v in ['-p', name]]])
            for key, expected in [('MemoryMax', 48 * 1024**3), ('MemoryHigh', 40 * 1024**3),
                                  ('MemorySwapMax', 2 * 1024**3)]:
                if f'{key}={expected}\n' not in record[unit + '.service']:
                    run(['systemctl', '--user', 'stop', unit + '.service'])
                    record['verification_failure'] = 'effective service limit differs: ' + key
                    break
            for key, expected in [('MemoryMax', 96 * 1024**3), ('MemoryHigh', 80 * 1024**3),
                                  ('MemorySwapMax', 4 * 1024**3)]:
                if f'{key}={expected}\n' not in record[SLICE]:
                    run(['systemctl', '--user', 'stop', unit + '.service'])
                    record['verification_failure'] = 'effective slice limit differs: ' + key
                    break
        (out / 'launch.json').write_text(json.dumps(record, indent=2) + '\n')
        if result.returncode or 'verification_failure' in record:
            raise RuntimeError('limited launch failed; see launch.json')
        print(unit + '.service')


if __name__ == '__main__':
    main()
