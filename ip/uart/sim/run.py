#!/usr/bin/env python3

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import tool

import argparse,hashlib,json,os,pathlib,re,shutil,subprocess
P=pathlib.Path(__file__).resolve().parents[1];ROOT=P.parents[1];O=P/'build'
a=argparse.ArgumentParser();a.add_argument('--gate',action='store_true');a.add_argument('--baseline',action='store_true');a.add_argument('--focus',action='store_true');a.add_argument('--overflow',action='store_true');a.add_argument('--big-endian',action='store_true');a.add_argument('--fault',type=int,default=0);a.add_argument('--half-ps',type=int,default=5000);args=a.parse_args()
iv=os.environ.get('IVERILOG',tool('iverilog', 'IVERILOG'));vvp=os.environ.get('VVP',str(pathlib.Path(iv).with_name('vvp')))
src=P/('baseline/rtl' if args.baseline else 'rtl');name=('baseline' if args.baseline else 'gate' if args.gate else 'rtl')+('_focus' if args.focus else '_overflow' if args.overflow else '')+f'_{args.half_ps}_{args.fault}'
if args.big_endian:name+='_be'
files=[f for f in sorted(src.glob('*')) if f.name not in ('uart_defines.v','uart_apb.v')]
cmd=[iv,'-g2012','-s','uart_tb','-o',str(O/(name+'.vvp')),f'-Puart_tb.FAULT={args.fault}',str(P/'sim/uart_tb.sv')]
if args.big_endian:cmd+=['-DENDIAN_BIG']
if args.gate:files=[O/'optimized/mapped.v',ROOT/'build/vendor_flash/cx55_functional.v'];cmd+=['-DGATE_NETLIST','-Puart_tb.GATE=1']
else:cmd+=['-I'+str(src)]
cmd+=list(map(str,files));sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();snapshot={str(p):sha(p) for p in [P/'sim/uart_tb.sv',pathlib.Path(__file__),*files]}
r=subprocess.run(cmd,capture_output=True,text=True);(O/(name+'-compile.log')).write_text(r.stdout+r.stderr);assert not r.returncode,r.stderr[-3000:]
r=subprocess.run([vvp,str(O/(name+'.vvp')),f'+half_ps={args.half_ps}',*(['+back_to_back_only'] if args.focus else ['+overflow_only'] if args.overflow else [])],capture_output=True,text=True,timeout=300)
log=r.stdout+r.stderr;(O/(name+'.log')).write_text(log);print(log[-4000:],flush=True)
if args.baseline and (args.focus or args.overflow) or args.fault:
 detectors=['RX_DATA'] if args.overflow else ['RX_DATA','RX_STATUS','RX_TIMEOUT'] if args.fault==2 else ['TX_MODEL']
 assert r.returncode and any(d in log for d in detectors),'Expected independent checker rejection'
 result='EXPECTED_FAILURE'
else:
 assert not r.returncode and ('UART_FOCUS_PASS' if args.focus or args.overflow else 'UART_PASS') in log and not re.search(r'FATAL|WARNING|ERROR|VIOLATION',log),name
 result='PASS'
assert snapshot=={str(p):sha(pathlib.Path(p)) for p in snapshot}
(O/(name+'.json')).write_text(json.dumps({'files':snapshot,'result':result,'log':log,'parameters':vars(args)},indent=2)+'\n')
