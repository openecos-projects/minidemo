#!/usr/bin/env python3
"""Independent pin scoreboard and unchanged N25Q model regression."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import tool

import argparse, hashlib, json, os, pathlib, re, shutil, subprocess
P=pathlib.Path(__file__).resolve().parents[1]; ROOT=P.parents[1]
a=argparse.ArgumentParser();a.add_argument('--generic-only',action='store_true');a.add_argument('--gate',action='store_true');a.add_argument('--case',action='append');args=a.parse_args()
OUT=P/'build';OUT.mkdir(exist_ok=True)
IV=os.environ.get('IVERILOG',tool('iverilog', 'IVERILOG'));VVP=os.environ.get('VVP',str(pathlib.Path(IV).with_name('vvp')))
MODEL=pathlib.Path(os.environ.get('N25Q_MODEL',ROOT/'sim/vendor/n25q'))
sources=[P/'sim/ip_tb.sv',*sorted((P/'rtl').glob('*.sv'))]
rows=[]
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
snapshot={str(p.relative_to(P)):digest(p) for p in sources+[pathlib.Path(__file__)]}
gate_hash=digest(OUT/'synth/mapped.v') if args.gate else None
def run(name,params,half=5000,vendor=False,gate=False,detector=None):
    if args.case and name not in args.case:return
    cmd=[IV,'-g2012','-s','ip_tb','-o',str(OUT/(name+'.vvp')),*params,*map(str,([P/'sim/ip_tb.sv',OUT/'synth/mapped.v',pathlib.Path(os.environ.get('CX55_CELLS',ROOT/'build/vendor_flash/cx55_functional.v'))] if gate else sources))]
    if gate:cmd+=['-DGATE_NETLIST','-Pip_tb.GATE=1']
    if vendor:cmd+=['-DVENDOR_MODEL','-I'+str(MODEL),str(MODEL/'code/N25Qxxx.v')]
    r=subprocess.run(cmd,capture_output=True,text=True);(OUT/(name+'-compile.log')).write_text(r.stdout+r.stderr)
    assert r.returncode==0,(name,r.stderr[-3000:])
    r=subprocess.run([VVP,str(OUT/(name+'.vvp')),f'+half_ps={half}'],cwd=OUT,capture_output=True,text=True,timeout=300)
    log=r.stdout+r.stderr;(OUT/(name+'.log')).write_text(log)
    found=re.search(r'IP_PASS .*',log)
    if detector:
        assert r.returncode and detector in log,(name,log[-2000:])
        print(name,'detected',detector,flush=True);rows.append({'name':name,'expected_failure':detector});return
    assert not r.returncode and found and not re.search(r'FATAL|WARNING|VIOLATION|ERROR|warning:|error:',log),(name,log[-3000:])
    print(name,found[0],flush=True);rows.append({'name':name,'summary':found[0],'half_ps':half})
run('generic',[])
run('relocated',["-Pip_tb.MAP_BASE=32'h80000000","-Pip_tb.REGS_BASE=32'h20000100",'-Pip_tb.NCS=4'],half=6250)
run('single_cs',['-Pip_tb.NCS=1'],half=10000)
run('negative_miso',['-Pip_tb.FAULT=1'],detector='MAP_DATA')
run('negative_mosi',['-Pip_tb.FAULT=2'],detector='MAP_OPCODE')
run('negative_speed',[],half=1000,detector='PIN_')
if args.gate:run('gate',["-Pip_tb.MAP_BYTES=32'h01000000"],gate=True)
if not args.generic_only:
    for line in (MODEL/'SHA256SUMS').read_text().splitlines():
        expected,name=line.split(None,1);relative=name.split('sim/vendor/n25q/',1)[-1]
        assert digest(MODEL/relative)==expected,relative
    shutil.copyfile(pathlib.Path(os.environ.get('FLASH_IMAGE',ROOT/'build/vendor_flash/data.vmf')),OUT/'data.vmf');shutil.copyfile(MODEL/'sfdp.vmf',OUT/'sfdp.vmf')
    if not args.case:
        run('max_cs',["-Pip_tb.NCS=8"],half=4000)
    run('n25q',['-Pip_tb.VENDOR=1'],vendor=True)
    run('n25q_125',['-Pip_tb.VENDOR=1'],half=4000,vendor=True)
    run('n25q_200',['-Pip_tb.VENDOR=1'],half=2500,vendor=True)
    run('n25q_216',['-Pip_tb.VENDOR=1'],half=2315,vendor=True)
    if args.gate:run('gate_n25q_200',["-Pip_tb.MAP_BYTES=32'h01000000",'-Pip_tb.VENDOR=1'],half=2500,vendor=True,gate=True)
    run('negative_flash_rate',['-Pip_tb.VENDOR=1'],half=2300,vendor=True,detector='FLASH_MAX_FREQ')
    
assert gate_hash==(digest(OUT/'synth/mapped.v') if args.gate else None),'Netlist changed during regression'
assert snapshot=={str(p.relative_to(P)):digest(p) for p in sources+[pathlib.Path(__file__)]},'Sources changed during regression'
(OUT/('results-selected.json' if args.case else 'results.json')).write_text(json.dumps({'files':{str(p.relative_to(P)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources+[pathlib.Path(__file__)]},'mapped_netlist_sha256':hashlib.sha256((OUT/'synth/mapped.v').read_bytes()).hexdigest() if args.gate else None,'results':rows},indent=2)+'\n')
