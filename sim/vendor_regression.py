#!/usr/bin/env python3
"""Independent Micron-model regression: four-state RTL and CX55 gate netlist.

The Micron model is unmodified, including its timing-error detectors. Any
runtime WARNING / ERROR / VIOLATION makes a positive test fail. Negative tests
must trip their specified detector. This is finite simulation, not a proof of
every possible trace or post-route timing signoff.
"""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[1] / "tools"))
from project_env import std_lib, tool

import concurrent.futures
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'build/vendor_flash'
MODEL=ROOT/'sim/vendor/n25q'
IVL=os.environ.get('IVERILOG',tool('iverilog', 'IVERILOG'))
VVP=os.environ.get('VVP',shutil.which('vvp') or str(Path(IVL).with_name('vvp')))
NETLIST=ROOT/'eval/yosys/out/fast_read_io/mapped_netlist.v'
LIB=Path(str(std_lib()))
OUT.mkdir(parents=True,exist_ok=True)
shutil.copy2(MODEL/'sfdp.vmf',OUT/'sfdp.vmf')

def command(cmd, cwd=ROOT):
    p=subprocess.run([str(x) for x in cmd],cwd=cwd,text=True,capture_output=True,timeout=120)
    if p.returncode: raise RuntimeError(p.stdout[-2000:]+p.stderr[-2000:])
    return p.stdout+p.stderr

def create_data():
    # Independent address-derived oracle; full 24-bit address space initialized.
    # Data include zero/ones, 55/AA, walking ones/zeros and mixed address hashes.
    byte_text=[f'{i:02x}\n' for i in range(256)]
    # Publish atomically: other verification jobs may snapshot this image.
    image_tmp=OUT/'data.vmf.tmp'
    with image_tmp.open('w') as f:
        for base in range(0,1<<24,1<<16):
            chunk=[]
            for a in range(base,base+(1<<16)):
                page=(a>>8)&7
                if page<4: value=(0,255,85,170)[page]
                elif page==4: value=1<<(a&7)
                elif page==5: value=255^(1<<(a&7))
                else:
                    x=(a*0x9e3779b1+0x7f4a7c15)&0xffffffff; x^=x>>16
                    value=(x^(x>>8)^(x>>24))&255
                chunk.append(byte_text[value])
            f.writelines(chunk)
    image_tmp.replace(OUT/'data.vmf')

def compile_case(name, fault=0, gate=False):
    cmd=[IVL,'-g2012','-s','spi_vendor_tb','-I'+str(MODEL),
         '-Pspi_vendor_tb.FAULT='+str(fault),'-o',OUT/(name+'.vvp')]
    if gate:
        cmd+=['-DGATE_NETLIST','-Pspi_vendor_tb.GATE=1']
    cmd += [ROOT/'sim/spi_vendor_tb.sv', NETLIST if gate else ROOT/'rtl/spi_fast/spi_flash.v']
    if gate: cmd += [OUT/'cx55_functional.v']
    cmd += [MODEL/'code/N25Qxxx.v']
    (OUT/(name+'-compile.log')).write_text(command(cmd))

def run_case(case):
    name,binary,mhz,seed,reads,resets,detector=case
    half=math.ceil(250000/mhz)
    cmd=[VVP,str(OUT/(binary+'.vvp')),f'+half_ps={half}',f'+seed={seed}',
         f'+random_reads={reads}',f'+reset_tests={resets}']
    p=subprocess.run(cmd,cwd=OUT,text=True,capture_output=True,timeout=120)
    log=p.stdout+p.stderr; (OUT/(name+'.log')).write_text(log)
    # No blanket suppression of vendor timing warnings, including reset tests.
    bad=re.search(r'WARNING|ERROR|VIOLATION|FATAL|warning:|error:',log)
    summary=re.search(r'VENDOR_PASS reads=(\d+) resets=(\d+) states=(\w+).*',log)
    if detector:
        assert detector in log,(name,'negative test was not detected',log[-1000:])
    else:
        assert p.returncode==0 and summary and not bad,(name,log[-2000:],bad.group() if bad else None)
        assert int(summary[1])==1110+reads+resets and int(summary[2])==resets,(name,summary[0])
    result=dict(name=name,command=cmd,returncode=p.returncode,expected_detector=detector,
                summary=summary[0] if summary else None,log=str(OUT/(name+'.log')))
    print('PASS',name, result['summary'] or detector,flush=True)
    return result

command(['sha256sum','-c',MODEL/'SHA256SUMS'])
create_data()
compile_case('rtl')
for fault in (1,2,3): compile_case('fault'+str(fault),fault=fault)
(OUT/'cell-models.log').write_text(command(['yosys','-Q','-T','-p',
    f'read_liberty -ignore_miss_func {LIB}; write_verilog -noattr {OUT / "cx55_functional.v"}']))
compile_case('gate',gate=True)
cases=[]
for mhz in (25,50,90,108):
    for seed in (20261123,0x13579bdf):
        cases.append((f'rtl_{mhz}_{seed}','rtl',mhz,seed,2048,160,None))
for mhz in (90,108):
    cases.append((f'gate_{mhz}','gate',mhz,0xeca501,1024,160,None))
cases += [
    ('negative_opcode','fault1',108,1,0,0,'data mismatch'),
    ('negative_miso_delay','fault2',108,1,0,0,'data mismatch'),
    ('negative_mosi_setup','fault3',108,1,0,0,'TIMING VIOLATION'),
    ('negative_overspeed','rtl',110,1,0,0,'STRICT_TIMING SCK exceeds'),
]
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    results=list(pool.map(run_case,cases))
manifest={
    'rtl_sha256':hashlib.sha256((ROOT/'rtl/spi_fast/spi_flash.v').read_bytes()).hexdigest(),
    'netlist_sha256':hashlib.sha256(NETLIST.read_bytes()).hexdigest(),
    'vendor_model_sha256':hashlib.sha256((MODEL/'code/N25Qxxx.v').read_bytes()).hexdigest(),
    'iverilog':IVL,'vvp':VVP,'results':results,
    'gate_note':'Boolean Liberty models, no SDF. Timing is evaluated separately by OpenSTA.',
    'strict_shell':'DQ1: old until tCLQX=1 ns, X until tCLQV=5 ns; exact fC=108 MHz. ECOS vendor protocol model unchanged.',
}
(OUT/'summary.json').write_text(json.dumps(manifest,indent=2)+'\n')
print('ALL',len(results),'VENDOR REGRESSIONS PASSED',flush=True)
