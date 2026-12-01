#!/usr/bin/env python3
"""Measure 256 additional sequential CPU instructions without UART throughput bias."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[2] / "tools"))
from project_env import cross_prefix

import json,re,shutil,subprocess
from common import *
V=['all_oldip',*VARIANTS];O=BUILD/'benchmark_four';O.mkdir(exist_ok=True)
gcc=cross_prefix() + 'gcc';objcopy=gcc.removesuffix('gcc')+'objcopy'
init=''' .option norvc
 .option norelax
 .section .text.start,"ax"
 .globl _start
_start:
 lui a0,0x10000
 addi a2,zero,0x80
 sb a2,3(a0)
 sb zero,1(a0)
 addi a2,zero,54
 sb a2,0(a0)
 addi a2,zero,3
 sb a2,3(a0)
 addi a2,zero,7
 sb a2,2(a0)
'''
end=''' addi a2,zero,65
 sb a2,0(a0)
 lui a3,%hi(park)
 addi a3,a3,%lo(park)
park:
 jalr zero,0(a3)
'''
tracked=[pathlib.Path(__file__),ROOT/'sw/link.ld',HERE/'common.py'];rows={}
for count in [0,256]:
 src=O/f'nop{count}.S';src.write_text(init+f' .rept {count}\n addi zero,zero,0\n .endr\n'+end)
 commands=[[gcc,'-march=rv32e','-mabi=ilp32e','-nostdlib','-nostartfiles','-Wl,--no-relax,-T,'+str(ROOT/'sw/link.ld'),'-o',str(O/f'nop{count}.elf'),str(src)],
 [objcopy,'-O','binary',str(O/f'nop{count}.elf'),str(O/f'nop{count}.bin')]]
 for i,cmd in enumerate(commands):
  r=subprocess.run(cmd,cwd=ROOT,capture_output=True);(O/f'compile-{count}-{i}.log').write_bytes(r.stdout+r.stderr);assert not r.returncode,r.stderr
 tracked.extend([src,O/f'nop{count}.bin'])
for v in V:
 rows[v]={}
 for kind in ['rtl','gate']:
  exe=BUILD/v/kind/'obj/Vminidemo';tracked.append(exe);cycles=[]
  for count in [0,256]:
   cmd=[str(exe),'--flash',str(O/f'nop{count}.bin'),'--expect-hex','41','--half-period-ps','5000','--max-cycles','250000']
   r=subprocess.run(cmd,cwd=ROOT,capture_output=True,timeout=120);(O/f'{v}-{kind}-{count}.log').write_bytes(r.stdout+r.stderr)
   assert not r.returncode and r.stdout==b'A',(v,kind,count,r.stderr)
   match=re.search(rb'UART complete=(\d+)',r.stderr);assert match;cycles.append(int(match[1]))
  delta=cycles[1]-cycles[0];assert delta>0
  rows[v][kind]={'nop0_complete_cycles':cycles[0],'nop256_complete_cycles':cycles[1],'additional_256_cycles':delta,'cycles_per_instruction':delta/256,'instructions_per_second_at_100mhz':100000000*256/delta}
 assert rows[v]['rtl']==rows[v]['gate'],v
 print('BENCHMARK_PASS',v,rows[v]['rtl'],flush=True)
(O/'results.json').write_text(json.dumps({'rows':rows,'files':{str(p):sha(p) for p in tracked},'scope':'Same CPU, no cache, sequential ADDI x0,x0,0. Subtract two programs with identical UART setup/output to cancel serial framing latency.'},indent=2)+'\n')
