#!/usr/bin/env python3
"""Independent UART transcript oracle for real CPU execution from SPI Flash."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument('--sim', type=Path, required=True)
p.add_argument('--uart-div', type=int, required=True)
p.add_argument('--half-ps', type=int, required=True)
p.add_argument('--gate', action='store_true')
p.add_argument('--asic', action='store_true', help='Pad-wrapped asic_top with functional IO adapter')
p.add_argument('--demo', action='store_true')
a = p.parse_args()
sim = a.sim.resolve()
image = ROOT / 'build/console.bin'
assert not (a.gate and a.asic)
kind = 'asic' if a.asic else 'gate' if a.gate else 'rtl'
out = ROOT / f'build/console_tests/{kind}_{a.uart_div}_{a.half_ps}'
out.mkdir(parents=True, exist_ok=True)
sha = lambda f: hashlib.sha256(f.read_bytes()).hexdigest()
if a.gate:
    manifest = json.loads((ROOT/'backend/out/synth/manifest.json').read_text())
    for name, digest in manifest['sources'].items():
        assert sha(ROOT/name) == digest, ('Stale gate source', name)
    proof = json.loads((ROOT/'backend/out/repaired/repair_check.json').read_text())
    assert sha(ROOT/'backend/out/repaired/minidemo.v') == proof['repaired_netlist_sha256']

HELP = (b'h  Help\r\ni  System information\r\ne  Echo mode (ESC to return)\r\n'
        b'd  Dump Flash page 0-F\r\nt  Run self-test\r\nq  Quit\r\n')
BOOT = b'\r\nECOS mini console\r\n' + HELP + b'> '
INFO = (b'CPU: ysyx_25010028, 16 registers, no RAM\r\n'
        + f'UART: optimized, 8N1, DIV={a.uart_div//16}\r\n'.encode()
        + b'Flash: spi_fast, 0x0B read-only, 16 MiB window\r\n'
          b'Demo pages: 0x30010000-0x30010FFF (256 bytes/page)\r\n> ')
PASS = b'Self-test\r\nUART PASS (SCR + loopback)\r\nFLASH PASS (256 checks)\r\nSELFTEST PASS\r\n> '

def expect(b): return 'expect ' + b.hex()
def send(b): return 'send ' + b.hex()
def dump(page, contents):
    base = 0x10000 + 256 * page
    s = f'\r\nFlash 0x{0x30000000+base:08X}\r\n'
    for offset in range(0, 256, 16):
        row = contents[base+offset:base+offset+16]
        assert len(row) == 16
        s += f'{offset:02X}: ' + ''.join(f'{b:02X} ' for b in row)
        s += '|' + ''.join(chr(b) if 32 <= b <= 126 else '.' for b in row) + '|\r\n'
    return (s + '> ').encode()

files = [sim, image, ROOT/'build/console.elf', ROOT/'build/console.isa.json',
         ROOT/'sw/console.S', ROOT/'sw/console.ld', ROOT/'sw/console_tables.py',
         ROOT/'sw/check_console.py', ROOT/'sim/console_main.cpp', Path(__file__),
         ROOT/'eval/soc_compare/sim/spi_flash_model.h', ROOT/'Makefile',
         ROOT/'rtl/minidemo.sv', ROOT/'rtl/spi_fast/spi_flash.v',
         ROOT/'rtl/vendor/ysyx_25010028.v', *sorted((ROOT/'ip/uart/rtl').glob('*.v'))]
if a.gate: files += [ROOT/'backend/out/repaired/minidemo.v', ROOT/'build/vendor_flash/cx55_functional.v']
if a.asic: files += [ROOT/'rtl/asic_top.sv', ROOT/'lib/tc_io.sv', ROOT/'rtl/filelist.f',
                    ROOT/'rtl/core.f', ROOT/'rtl/pad_map.csv',
                    ROOT/'lib/vendor/icsIOA_N55_3P3.v', ROOT/'sim/asic/filelist.f',
                    ROOT/'sim/asic/verilator.f', ROOT/'sim/asic/lint.vlt',
                    ROOT/'sim/asic/pbmux_functional.v', ROOT/'sim/asic/run.py']
snapshot = {str(f): sha(f) for f in files}
results = []
def run(name, actions, img=image, reject=None, cycles=300000000):
    script = out/(name+'.script')
    script.write_text('\n'.join(actions)+'\n')
    cmd = [str(sim), '--flash', str(img), '--script', str(script),
           '--half-period-ps', str(a.half_ps), '--max-cycles', str(cycles)]
    if not a.demo: cmd += ['--quiet']
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=600)
    (out/(name+'.log')).write_bytes(r.stdout+r.stderr)
    if reject:
        assert r.returncode and reject.encode() in r.stderr, (name, r.stderr[-2000:])
        counts = {}
    else:
        assert r.returncode == 0 and b'CONSOLE_PASS' in r.stderr, (name, r.stderr[-3000:])
        counts = {k.decode(): int(v) for k, v in re.findall(rb'(cycles|tx|rx|flash_words)=(\d+)', r.stderr)}
    results.append({'name': name, 'result': 'EXPECTED_FAILURE' if reject else 'PASS',
                    **counts, 'script_sha256': sha(script), 'image_sha256': sha(img),
                    'log_sha256': sha(out/(name+'.log')), 'command': cmd})
    if a.demo: print(r.stdout.decode('ascii'), end='')
    print('CONSOLE_TEST', kind, name, results[-1]['result'], counts, flush=True)

contents = image.read_bytes()
actions = [expect(BOOT), send(b'h'), expect(HELP+b'> '), send(b'i'), expect(INFO),
           send(b'e'), expect(b'Echo mode; ESC returns.\r\n')]
echo = b'hello ecos console\r\n' if a.demo else bytes(i for i in range(256) if i != 27)
for i in range(0, len(echo), 8):
    actions += [send(echo[i:i+8]), expect(echo[i:i+8])]
actions += [send(b'\x1b'), expect(b'\r\nEcho done.\r\n> ')]
for page in ([0] if a.demo else [0, 1, 15]):
    actions += [send(b'd'), expect(b'Page [0-F]: '), send(f'{page:x}'.encode()), expect(dump(page, contents))]
actions += [send(b't'), expect(PASS), send(b'q'), expect(b'Console exited.\r\n')]
run('demo' if a.demo else 'commands', actions)
if not a.demo:
    actions = [expect(BOOT), send(b'\r\n\t '), 'wait 50000',
               send(b'?'), expect(b'? Unknown command; h for help.\r\n> '),
               send(b'\x00'), expect(b'? Unknown command; h for help.\r\n> '),
               send(b'D'), expect(b'Page [0-F]: '), send(b'g'),
               expect(b'Invalid page; use 0-F.\r\nPage [0-F]: '),
               send(b'\x1b'), expect(b'\r\n> '), send(b'HI'), expect(HELP+b'> '+INFO),
               send(b'T'), expect(PASS), send(b't'), expect(PASS)]
    run('input-and-repeat', actions)
    if not a.gate:
        actions = [expect(BOOT)]
        for page in range(16):
            actions += [send(b'd'), expect(b'Page [0-F]: '), send(f'{page:X}'.encode()), expect(dump(page, contents))]
        run('all-pages', actions)
    changed = bytearray(contents)
    changed[0x103ff] ^= 1
    bad = out/'damaged-data.bin'; bad.write_bytes(changed)
    run('flash-failure', [expect(BOOT), send(b't'),
        expect(b'Self-test\r\nUART PASS (SCR + loopback)\r\nFLASH FAIL\r\n> '),
        send(b'd'), expect(b'Page [0-F]: '), send(b'3'), expect(dump(3, changed)),
        send(b'h'), expect(HELP+b'> ')], bad)
    run('reset-recovery', [expect(BOOT), send(b'e'), expect(b'Echo mode; ESC returns.\r\n'),
                          send(b'abc'), expect(b'abc'), 'reset', expect(BOOT), send(b't'), expect(PASS)])
    run('rx-error-recovery', [expect(BOOT), 'badstop 55',
        expect(b'\r\nUART RX error; input cleared.\r\n> '), send(b'i'), expect(INFO)])
    run('quit-and-reset', [expect(BOOT), send(b'q'), expect(b'Console exited.\r\n'),
        send(b'hit'), 'wait 100000', 'reset', expect(BOOT), send(b'Q'),
        expect(b'Console exited.\r\n'), send(b'h'), 'wait 100000'])
    run('detector-output', [expect(b'bad banner')], reject='UART mismatch')
    run('detector-timeout', [expect(BOOT)], reject='console timeout', cycles=100)
assert all(sha(Path(f)) == digest for f, digest in snapshot.items()), 'Inputs changed during testing'
(out/'results.json').write_text(json.dumps({'configuration': 'asic_top + uart_opt + spi_fast' if a.asic else 'uart_opt + spi_fast', 'kind': kind,
    'uart_clocks_per_bit': a.uart_div, 'half_period_ps': a.half_ps,
    'files': snapshot, 'results': results}, indent=2)+'\n')
print('CONSOLE_SUITE_PASS', out/'results.json', flush=True)
