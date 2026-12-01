#!/usr/bin/env python3
"""Strict flash acceptance: protocol, data, arbitrary-phase reset and pin timing."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[2] / "tools"))
from project_env import tool

import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

ROOT=Path(__file__).resolve().parents[2]
MODEL=ROOT/'sim/vendor/n25q'
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--baseline',action='store_true',help='Demonstrate reset failure in archived pre-fix RTL')
p.add_argument('--quick',action='store_true')
p.add_argument('--rtl-only',action='store_true')
p.add_argument('--jobs',type=int,default=2)
a=p.parse_args()
OUT=ROOT/'build/flash_acceptance'/('baseline' if a.baseline else 'quick' if a.quick else 'final')
OUT.mkdir(parents=True,exist_ok=True)
RTL=ROOT/'build/flash_acceptance/baseline/spi_flash.v' if a.baseline else ROOT/'rtl/spi_fast/spi_flash.v'
NET=ROOT/'eval/yosys/out/fast_read_io/mapped_netlist.v'
IVL=os.environ.get('IVERILOG',tool('iverilog', 'IVERILOG'))
VVP=os.environ.get('VVP',str(Path(IVL).with_name('vvp')))
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
compiled_rtl_hash=digest(RTL)
compiled_net_hash=digest(NET) if not a.rtl_only and not a.baseline else None
compiled_tb_hash=digest(ROOT/'sim/acceptance/flash_tb.sv')
compiled_runner_hash=digest(Path(__file__))
subprocess.run(['sha256sum','-c',str(MODEL/'SHA256SUMS')],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
for name,src in [('data.vmf',ROOT/'build/vendor_flash/data.vmf'),('sfdp.vmf',MODEL/'sfdp.vmf')]:
    dst=OUT/name
    if name=='data.vmf':assert src.stat().st_size==3*(1<<24),'Generate the complete vendor data image first'
    if dst.is_symlink():dst.unlink()
    shutil.copy2(src,dst)
def compile_case(name,gate=False,fault=0):
    cmd=[IVL,'-g2012','-s','flash_tb','-I'+str(MODEL),'-Pflash_tb.FAULT='+str(fault),'-o',str(OUT/(name+'.vvp'))]
    if gate:cmd+=['-DGATE_NETLIST','-Pflash_tb.GATE=1']
    cmd += [str(ROOT/'sim/acceptance/flash_tb.sv'),str(NET if gate else RTL)]
    if gate:cmd+=[str(ROOT/'build/vendor_flash/cx55_functional.v')]
    cmd += [str(MODEL/'code/N25Qxxx.v')]
    r=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True,timeout=120)
    (OUT/(name+'-compile.log')).write_text(r.stdout+r.stderr)
    if r.returncode:raise RuntimeError(r.stdout+r.stderr)
compile_case('rtl')
if not a.baseline and not a.rtl_only:compile_case('gate',True)
cases=[]
if a.baseline:
    cases=[('baseline_reset','rtl',2315,1,1,'PIN_')]
elif a.quick:
    cases=[('rtl_data_108','rtl',2315,0,1,None),('rtl_reset_108','rtl',2315,1,1,None)]
else:
    for mhz,half in [(25,10000),(50,5000),(90,2778),(108,2315)]:
        for seed in [20261124,0x13579bdf]:
            cases.append((f'rtl_data_{mhz}_{seed}','rtl',half,0,seed,None))
    for mhz,half in [(50,5000),(108,2315)]:
        cases.append((f'rtl_reset_{mhz}','rtl',half,1,20261124,None))
        if not a.rtl_only:
            cases.append((f'gate_data_{mhz}','gate',half,0,20261124,None))
            cases.append((f'gate_reset_{mhz}','gate',half,1,20261124,None))
    for fault,detector in [(1,'PIN_OPCODE'),(2,'APB_DATA'),(3,'PIN_MOSI_SETUP'),
                           (4,'APB_MASTER'),(5,'APB_SERIAL_COUNT')]:
        compile_case('fault'+str(fault),fault=fault)
        cases.append((f'negative_{fault}','fault'+str(fault),2315,0,1,detector))
    cases.append(('negative_overspeed','rtl',2273,0,1,'PIN_FREQ'))
def run(case):
    name,binary,half,scenario,seed,detector=case
    cmd=[VVP,str(OUT/(binary+'.vvp')),f'+half_ps={half}',f'+scenario={scenario}',f'+seed={seed}',
         '+random_reads='+str(64 if a.quick else 1024)]
    if a.quick:cmd+=['+reset_offsets=164','+phase_count=4','+width_count=1']
    r=subprocess.run(cmd,cwd=OUT,capture_output=True,text=True,timeout=600)
    log=r.stdout+r.stderr; path=OUT/(name+'.log');path.write_text(log)
    summary=re.search(r'ACCEPT_PASS .*',log)
    bad=re.search(r'WARNING|ERROR|VIOLATION|FATAL|warning:|error:',log)
    if detector:
        assert detector in log,(name,'detector missing',log[-2000:])
    else:
        assert r.returncode==0 and summary and not bad,(name,log[-2000:],bad.group() if bad else None)
    row={'name':name,'command':cmd,'returncode':r.returncode,'expected_detector':detector,
         'summary':summary[0] if summary else None,'log':str(path),'log_sha256':digest(path)}
    print('PASS',name,row['summary'] or detector,flush=True)
    return row
with concurrent.futures.ThreadPoolExecutor(max_workers=a.jobs) as pool:
    rows=list(pool.map(run,cases))
manifest={'rtl_sha256':digest(RTL),'testbench_sha256':digest(ROOT/'sim/acceptance/flash_tb.sv'),
          'runner_sha256':digest(Path(__file__)),'vendor_sha256':digest(MODEL/'code/N25Qxxx.v'),
          'data_sha256':digest(OUT/'data.vmf'),'netlist_sha256':digest(NET) if not a.rtl_only and not a.baseline else None,
          'results':rows,'gate_note':'Boolean Liberty cells, no SDF; STA is a separate acceptance check.'}
assert manifest['rtl_sha256']==compiled_rtl_hash
assert manifest['testbench_sha256']==compiled_tb_hash
assert manifest['runner_sha256']==compiled_runner_hash
assert manifest['netlist_sha256']==compiled_net_hash
(OUT/'summary.json').write_text(json.dumps(manifest,indent=2)+'\n')
print('ALL',len(rows),'ACCEPTANCE CASES PASSED',flush=True)
