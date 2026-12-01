#!/usr/bin/env python3
"""Reproducible pin-timing/throughput regressions; build both variants first."""
import json
import math
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'build/spi-regression'
OUT.mkdir(exist_ok=True)
rows = []

def run(variant, mhz, delay=5000, failure=None, soc=False):
    half = math.ceil(250000 / mhz)
    exe = ROOT / 'build' / (f'obj_dir_{variant}/Vminidemo' if soc else
                           f'spi_unit_{variant}/Vspi_flash')
    cmd = [str(exe)]
    if soc:
        cmd += ['--flash', 'build/hello.bin', '--half-period-ps', str(half),
                '--flash-tclqv-ps', str(delay)]
    else:
        cmd += [str(half), str(delay)]
    result = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True, timeout=60)
    log = result.stdout + result.stderr
    name = f'{variant}_{"soc" if soc else "apb"}_{mhz}MHz_{delay}ps'
    (OUT / (name + '.log')).write_text(log)
    if failure:
        assert result.returncode != 0 and failure in log, (name, log)
    else:
        assert result.returncode == 0 and 'PASS' in log, (name, log)
    rows.append(dict(case=name, command=cmd, expected_failure=failure,
                     returncode=result.returncode,
                     summary=[line for line in log.splitlines() if 'PASS' in line or 'FAIL' in line]))
    print(name, rows[-1]['summary'], flush=True)

for f in (25, 50, 90, 94, 100, 108):
    run('fast', f)
    run('fast', f, soc=True)
run('fast', 108, 1000)  # earliest valid MISO changes (hold-side check)
run('fast', 108, 6900)  # close to ideal RTL's 6.945 ns sample window
run('fast', 108, 7000, failure='APB data mismatch')
run('fast', 110, failure='frequency limit')
run('legacy', 25)
run('legacy', 50)
run('legacy', 54)
run('legacy', 55, failure='frequency limit')
(OUT / 'summary.json').write_text(json.dumps(rows, indent=2) + '\n')
print(f'{len(rows)} cases passed; {OUT}/summary.json')
