#!/usr/bin/env python3
"""Validate CX55 pad integration with unchanged vendor models and pin tests."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[2] / "tools"))
from project_env import io_lib, tool

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import selectors
import re
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'build/asic'
OUT.mkdir(parents=True, exist_ok=True)
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--build-only', action='store_true')
p.add_argument('--uart-div', type=int, default=432)
a = p.parse_args()
sha = lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest()

def run(cmd, name, timeout=600):
    result = subprocess.run(list(map(str, cmd)), cwd=ROOT, capture_output=True, timeout=timeout)
    (OUT / (name + '.log')).write_bytes(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError(f'{name} failed:\n{(result.stdout+result.stderr)[-4000:].decode(errors="replace")}')
    print('PASS', name, flush=True)
    return result.stdout.decode(errors='replace')

def filelist(path):
    sources, includes, defines = [], [], []
    for line in path.read_text().splitlines():
        s = line.strip()
        if not s or s.startswith('//'): continue
        if s.startswith('-f '):
            ss, ii, dd = filelist(ROOT/s[3:])
            sources += ss; includes += ii; defines += dd
        elif s.startswith('+incdir+'): includes.append(s[8:])
        elif s.startswith('+define+'): defines.append(s[8:])
        else: sources.append(s)
    return sources, includes, defines

sources, includes, defines = filelist(ROOT/'rtl/filelist.f')
inputs = [ROOT/s for s in sources] + [ROOT/'ip/uart/rtl/uart_defines.v',
    ROOT/'rtl/include/soc_define.sv', ROOT/'sim/console_main.cpp', ROOT/'sim/main.cpp',
    ROOT/'sim/console_test.py', ROOT/'eval/soc_compare/sim/spi_flash_model.h',
    ROOT/'sim/spi_flash_model.h', ROOT/'lib/vendor/icsIOA_N55_3P3.v',
    ROOT/'lib/vendor/SHA256SUMS', ROOT/'lib/README.md', ROOT/'rtl/ASIC.md',
    ROOT/'rtl/pad_map.csv', ROOT/'Makefile', ROOT/'rtl/filelist.f', ROOT/'rtl/core.f']
inputs += [x for x in (ROOT/'sim/asic').iterdir() if x.is_file()]
snapshot = {str(x.relative_to(ROOT)): sha(x) for x in inputs}
run(['sha256sum','-c','lib/vendor/SHA256SUMS'],'vendor_hashes')
run(['make','all','build/console.bin',f'UART_DIV={a.uart_div}'],'firmware')
flags = ['--top-module','asic_top','--prefix','Vminidemo','--timescale-override','1ns/1ps',
    '--no-timing','--assert','--trace','-Wno-DECLFILENAME','-Wno-UNUSEDSIGNAL',
    '-Wno-UNUSEDPARAM','-Wno-EOFNEWLINE','sim/vendor.vlt','sim/local.vlt',
    'sim/asic/lint.vlt','-f','sim/asic/verilator.f']
run(['verilator','--lint-only','-Wall',*flags],'lint')
for name,main in [('hello','sim/main.cpp'),('console','sim/console_main.cpp')]:
    run(['verilator','--cc','--exe','--build','-j','2',*flags,
         '--Mdir',OUT/(name+'_obj'),'-CFLAGS',f'-std=c++17 -DUART_CLKS_PER_BIT={a.uart_div}',ROOT/main],name+'_build')
if a.build_only: sys.exit(0)
assert a.uart_div == 432, 'Full vendor timing test uses SYS50MHz, UART_DIV=432'

# Preserve macros through synthesis. Use the actual PDK Liberty for pin
# directions, not the behavioral simulation implementation.
io_lib = Path(os.environ.get('CX55_IO_LIB', str(io_lib())))
ys = [f'read_liberty -lib -ignore_miss_func {io_lib}',
      'read_verilog -sv '+' '.join('-I'+s for s in includes)+' '+
      ' '.join('-D'+s for s in defines)+' '+' '.join(sources),
      'hierarchy -check -top asic_top','synth -top asic_top -flatten -noabc',
      'check -assert','select -assert-count 9 t:P65_1233_PBMUX',
      'select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*',
      f'write_json {OUT}/chip.json', f'write_verilog -noattr {OUT}/chip.v']
(OUT/'chip.ys').write_text('\n'.join(ys)+'\n')
run(['yosys','-Q','-T','-s',OUT/'chip.ys'],'synthesis')
design=json.loads((OUT/'chip.json').read_text())['modules']['asic_top']
pads={n:c for n,c in design['cells'].items() if c['type']=='P65_1233_PBMUX'}
assert len(pads)==9
input_names={'clk','reset','uart_rx','spi_miso'}
for port in design['ports']:
    matches=[(n,c) for n,c in pads.items() if c['connections']['PAD']==design['ports'][port]['bits']]
    assert len(matches)==1,(port,matches)
    n,c=matches[0]; k=c['connections']; enabled='0' if port in input_names else '1'
    assert k['OE']==[enabled] and k['IE']==['1' if enabled=='0' else '0'],n
    assert k['PU']==['0'] and k['PD']==['0'] and k['DS0']==['0'] and k['DS1']==['1'],n
    assert k['CS']==['0' if port=='reset' else '1'],n
for row in csv.DictReader((ROOT/'rtl/pad_map.csv').open()):
    cell_name=row['macro_instance'].replace('/', '.')
    cell=design['cells'][cell_name]
    assert cell['type']==row['cell']
    assert cell['connections']['PAD']==design['ports'][row['port']]['bits']
    for pin in ('OE','IE','CS','PU','PD','DS0','DS1'):
        assert cell['connections'][pin]==[row[pin]],(cell_name,pin)

iver = os.environ.get('IVERILOG') or shutil.which('iverilog')
if not iver:
    iver = tool('iverilog', 'IVERILOG')
assert Path(iver).is_file(), 'Set IVERILOG to an installed Icarus Verilog executable'
iver=Path(iver); prefix=iver.parent.parent
ivl=prefix/'lib/x86_64-linux-gnu/ivl'
ivcmd=[iver,*(['-B',ivl] if ivl.exists() else []),'-g2012']
vvp=os.environ.get('VVP') or str(iver.with_name('vvp'))
adapter=(ROOT/'sim/asic/pbmux_functional.v').read_text().replace('module P65_1233_PBMUX (','module P65_1233_PBMUX_functional (')
(OUT/'pbmux_functional.v').write_text(adapter)
run([*ivcmd,'-s','pad_tb','-o',OUT/'pad.vvp','lib/vendor/icsIOA_N55_3P3.v',
     OUT/'pbmux_functional.v','sim/asic/pad_tb.sv'],'pad_compile')
assert 'PAD_EQUIVALENCE_PASS 64' in run([vvp,OUT/'pad.vvp','+bus_conflict_off'],'pad_equivalence')
# Compile the original cell model in a full-chip simulation alongside a
# separately named functional-adapter chip, comparing every output event.
ref_io=(ROOT/'lib/tc_io.sv').read_text().replace('tc_io_','ref_tc_io_').replace('P65_1233_PBMUX','P65_1233_PBMUX_functional')
(OUT/'ref_io.sv').write_text(ref_io)
ref_top=(ROOT/'rtl/asic_top.sv').read_text().replace('module asic_top (','module asic_top_functional (').replace('tc_io_','ref_tc_io_')
(OUT/'ref_top.sv').write_text(ref_top)
image=(ROOT/'build/hello.bin').read_bytes()
(OUT/'hello.hex').write_text('\n'.join(f'{v:02x}' for v in image+bytes([255])*(65536-len(image)))+'\n')
sim_sources,sim_includes,sim_defines=filelist(ROOT/'sim/asic/filelist.f')
# Icarus 11 requires the optional parameter keyword on this original CPU
# declaration. Normalize only that declaration in a generated build copy.
core=(ROOT/'rtl/vendor/ysyx_25010028.v').read_bytes()
old=b"module ysyx_25010028_PC #(PC_START"
assert core.count(old)==1
(OUT/'core_iverilog.v').write_bytes(core.replace(old,b"module ysyx_25010028_PC #(parameter PC_START"))
sim_sources=[str(OUT/'core_iverilog.v') if s=='rtl/vendor/ysyx_25010028.v' else s for s in sim_sources]
run([*ivcmd,'-s','chip_tb','-o',OUT/'chip.vvp',
     *['-I'+s for s in sim_includes],*['-D'+s for s in sim_defines],*sim_sources,
     OUT/'pbmux_functional.v',OUT/'ref_io.sv',OUT/'ref_top.sv','sim/asic/chip_tb.sv'],'chip_compile')
for reset_at in [0,6000,100000]:
    assert 'CHIP_VENDOR_PASS' in run([vvp,OUT/'chip.vvp','+image='+str(OUT/'hello.hex'),
        f'+reset_at={reset_at}','+bus_conflict_off'],f'vendor_boot_{reset_at}')
env=dict(os.environ,MINIDEMO_SIM=str(OUT/'hello_obj/Vminidemo'))
with (OUT/'hello_tests.log').open('w') as log:
    subprocess.run([sys.executable,'sim/check.py'],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
run([sys.executable,'sim/console_test.py','--asic','--sim',OUT/'console_obj/Vminidemo',
     '--uart-div','432','--half-ps','10000'],'console_tests')
# Verify that q/Q causes the modeled firmware to transmit its exit marker and
# the interactive simulator exits normally after draining the UART.
for command in (b'q',b'Q'):
    proc=subprocess.Popen([str(OUT/'console_obj/Vminidemo'),'--flash',str(ROOT/'build/console.bin')],
        cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    selector=selectors.DefaultSelector();selector.register(proc.stdout,selectors.EVENT_READ)
    output=bytearray();sent=False;deadline=time.monotonic()+30
    while time.monotonic()<deadline and proc.poll() is None:
        for key,_ in selector.select(0.1):
            output.extend(key.fileobj.read1(4096))
            if not sent and output.endswith(b'> '):
                proc.stdin.write(command);proc.stdin.flush();sent=True
    if proc.poll() is None:
        proc.kill();raise RuntimeError('interactive quit timed out')
    output.extend(proc.communicate(timeout=2)[0]);selector.close()
    assert sent and proc.returncode==0 and output.endswith(b'Console exited.\r\n'),command
    (OUT/f'interactive_{command.decode()}.log').write_bytes(output)
    print('PASS interactive_'+command.decode(),flush=True)
assert all(sha(ROOT/n)==h for n,h in snapshot.items()), 'Inputs changed during acceptance'
result={'result':'PASS','top':'asic_top','physical_io_cells':9,'io_cell':'P65_1233_PBMUX',
        'pad_four_state_cases':64,'vendor_chip_boot_cases':3,'hello_cases':6,'console_cases':9,
        'io_liberty':str(io_lib),'io_liberty_sha256':sha(io_lib),'files':snapshot,
        'logs':{str(OUT/(name+'.log')).removeprefix(str(ROOT)+'/'):sha(OUT/(name+'.log')) for name in [
            'vendor_hashes','firmware','lint','hello_build','console_build','synthesis',
            'pad_compile','pad_equivalence','chip_compile','vendor_boot_0','vendor_boot_6000',
            'vendor_boot_100000','hello_tests','console_tests','interactive_q','interactive_Q']}}
(OUT/'validation.json').write_text(json.dumps(result,indent=2)+'\n')
print('ASIC_ACCEPTANCE_PASS',OUT/'validation.json',flush=True)
