#!/usr/bin/env python3
"""Run RV32 IP integration checks in an unused output directory."""
import argparse
import json
import os
import re
import subprocess
import sys

from build import executable, sha, source_files
from ip_contract import ROOT, HERE, MAP, generate, require
from ip_metrics import BASELINE, compare_benchmark


def check(out, system, unit=None):
    def run(name, command):
        print(name, flush=True)
        log = out/(name+'.log')
        with log.open('w') as stream:
            status = subprocess.run(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT, timeout=600)
        require(status.returncode == 0, f'{name} failed, see {log}')
        return log.read_text()

    compiler = executable(os.environ.get('IVERILOG', 'iverilog'))
    runtime = executable(os.environ.get('VVP', 'vvp'))
    inputs = source_files(['verilator','-f','rtl/rv32_soc.f'])
    # Icarus interprets nested -f paths relative to their parent file.
    sources = [p for p in inputs if p.suffix in ('.sv','.v') and
               not p.relative_to(ROOT).as_posix().startswith(('ip/rv32_core/','ip/bootrom/','ip/sram/'))]
    tb = HERE/'ip_contract_tb.sv'
    watched = inputs + [tb, MAP, HERE/'ip_contract.py', HERE/'ip_check.py', HERE/'ip_metrics.py',
                        HERE/'build.py', ROOT/'sw/rv32/main.c', ROOT/'sw/rv32/link.ld',
                        ROOT/'ip/bootrom/sw/boot.c', BASELINE]
    if unit:
        require(re.fullmatch('[a-z][a-z0-9_]*', unit), 'Invalid IP name')
        driver = ROOT/'ip'/unit/'sim/unit.py'
        require(driver.is_file(), f'Missing standalone driver {driver}')
        watched.append(driver)
    if system or unit == 'bootrom':
        watched.append(ROOT/'ip/bootrom/tools/build_rom.py')
    if system:
        watched.extend([HERE/'fabric_test.py', HERE/'benchmark.py'])
    def fingerprints():
        return {str(p.relative_to(ROOT)): sha(p) for p in watched}
    before = fingerprints()
    head = subprocess.check_output(['git','rev-parse','HEAD'], cwd=ROOT, text=True).strip()
    tools = {str(t): sha(t) for t in (compiler, runtime)}
    count = generate(out)
    evidence = []
    if system or unit == 'bootrom':
        boot = out/'rom'
        run('boot', [sys.executable,'ip/bootrom/tools/build_rom.py','--check','--out',boot])
        evidence.extend([boot/'results.json', out/'boot.log'])
    if unit:
        opts = ['--firmware',boot/'boot.bin'] if unit == 'bootrom' else []
        run('unit', [sys.executable,driver,'--out',out/'unit',*opts])
        report = out/'unit/results.json'
        data = json.loads(report.read_text())
        require(data['status'] == 'PASS' and data['tests'], 'Missing standalone test coverage')
        evidence.extend([report, out/'unit.log'])
    binary = out/'contract.vvp'
    cmd = [compiler,'-g2012','-s','ip_contract_tb','-o',binary,'-I',out,
           '-Irtl/include','-Iip/uart/rtl','-Iip/i2c/rtl',*sources,tb]
    run('compile', cmd)
    log = run('mmio', [runtime,binary])
    match = re.search(r'^IP_CONTRACT_PASS transactions=(\d+)$', log, re.M)
    require(match, 'Missing bus test marker')
    result = {'scope': 'Peripheral bridge and wiring', 'ports': count, 'transactions': int(match[1]),
              'standalone_ip': unit,
              'sources': before, 'tools': tools, 'compile': list(map(str, cmd)), 'head': head}
    evidence.extend(out/f for f in ('ip_map.h','ip_ports.svh','ip_cases.svh','compile.log','mmio.log','contract.vvp'))
    if system:
        run('fabric', [sys.executable,HERE/'fabric_test.py','--out',out/'fabric','--rom-image',boot/'boot.bin'])
        fabric = json.loads((out/'fabric/results.json').read_text())
        require(fabric['status'] == 'PASS' and [t['seed'] for t in fabric['tests']] == [1,73,2026], 'Fabric seeds')
        bench = out/'benchmark'
        run('benchmark', [sys.executable,HERE/'benchmark.py','--out',bench])
        result['performance'] = compare_benchmark(json.loads(BASELINE.read_text()),
                                                  json.loads((bench/'results.json').read_text()), bench/'flash.bin')
        result['scope'] += ', ROM image, fabric and application benchmarks'
        evidence += [out/'fabric/results.json',bench/'results.json',out/'fabric.log',out/'benchmark.log']
    require(before == fingerprints(), 'Inputs changed during simulation')
    require(all(sha(t) == digest for t, digest in tools.items()), 'Simulator changed during checks')
    result['evidence'] = {str(f.relative_to(out)): sha(f) for f in evidence}
    result['status'] = 'PASS_IP_INTEGRATION_CHECKS'
    (out/'results.json').write_text(json.dumps(result, indent=2)+'\n')
    print(result['status'], result['transactions'], out)


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('The simulation drivers require Python assertions')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True)
    parser.add_argument('--unit', help='First run ip/<name>/sim/unit.py with a fresh --out directory')
    parser.add_argument('--system', action='store_true', help='Add ROM, fabric and application tests')
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', args.run):
        parser.error('Expected a single run name')
    run_dir = ROOT/'build/runs'/args.run
    run_dir.mkdir(parents=True, exist_ok=False)
    path = run_dir/'ip_check'
    path.mkdir()
    try:
        check(path, args.system, args.unit)
    except Exception as exc:
        (path/'failure.json').write_text(json.dumps({'status': 'FAILED', 'error': str(exc)})+'\n')
        raise
