#!/usr/bin/env python3
"""CPU-executed MMIO/flash tests against independent SPI/UART pin models."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[2] / "tools"))
from project_env import cross_prefix

import argparse,json,re,subprocess,shutil
from oldip_common import *
a=argparse.ArgumentParser();a.add_argument('variant',choices=VARIANTS);a.add_argument('--gate',action='store_true');args=a.parse_args()
v=args.variant;kind='gate' if args.gate else 'rtl';O=BUILD/v/kind;O.mkdir(parents=True,exist_ok=True)
def command(cmd,name,timeout=300):
 r=subprocess.run(list(map(str,cmd)),cwd=ROOT,capture_output=True,timeout=timeout)
 (O/(name+'.log')).write_bytes(r.stdout+r.stderr)
 assert r.returncode==0,(name,(r.stdout+r.stderr)[-3000:]);return r
gcc=cross_prefix() + 'gcc'
copy=gcc.removesuffix('gcc')+'objcopy'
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
park=''' lui a3,%hi(park)
 addi a3,a3,%lo(park)
park:
 jalr zero,0(a3)
'''
def firmware(name,asm):
 src=O/(name+'.S');src.write_text(asm)
 command([gcc,'-march=rv32e','-mabi=ilp32e','-nostdlib','-nostartfiles','-DUART_CLKS_PER_BIT=864','-Wl,--no-relax,-T,'+str(ROOT/'sw/link.ld'),'-o',O/(name+'.elf'),src],'firmware-'+name)
 command([copy,'-O','binary',O/(name+'.elf'),O/(name+'.bin')],'objcopy-'+name)
 return O/(name+'.bin')
hello=firmware('hello',(ROOT/'sw/hello.S').read_text())
reg='';expect=[]
for value in [0xa5,0,0xff,0x5a]:
 reg+=f' addi a2,zero,{value}\n sb a2,7(a0)\n lbu a2,7(a0)\n sb a2,0(a0)\n';expect.append(value)
for offset,value in [(3,3),(1,0),(4,0)]:
 reg+=f' lbu a2,{offset}(a0)\n sb a2,0(a0)\n';expect.append(value)
for offset,value in [(0,54),(1,0)]:
 reg+=f' addi a1,zero,0x80\n sb a1,3(a0)\n lbu a2,{offset}(a0)\n addi a1,zero,3\n sb a1,3(a0)\n sb a2,0(a0)\n';expect.append(value)
registers=firmware('registers',init+reg+park)
delay=' .rept 420\n addi zero,zero,0\n .endr\n'
rx=firmware('receive',init+delay+' lbu a1,5(a0)\n lbu a2,0(a0)\n sb a1,0(a0)\n sb a2,0(a0)\n'+park)
loop=firmware('loopback',init+' addi a1,zero,16\n sb a1,4(a0)\n addi a2,zero,0xa5\n sb a2,0(a0)\n'+delay+' lbu a2,0(a0)\n sb zero,4(a0)\n sb a2,0(a0)\n'+park)
images={'hello':hello,'registers':registers,'receive':rx,'loopback':loop}
changed=O/'changed.bin';changed.write_bytes(hello.read_bytes().replace(b'hello ecos\n',b'HELLO ECOS\n'))
assert hello.read_bytes()[:4]==bytes.fromhex('37050010')
bad=O/'bad.bin';bad.write_bytes(bytes.fromhex('37050020')+hello.read_bytes()[4:])
files=[BUILD/v/'repaired/minidemo.v',ROOT/'build/vendor_flash/cx55_functional.v'] if args.gate else sources(v)
cmd=['verilator','--cc','--exe','--build','-j','2','--top-module','minidemo','--timescale-override','1ns/1ps','--no-timing','--assert','--trace','--Mdir',O/'obj','-CFLAGS','-std=c++17 -DUART_CLKS_PER_BIT=864 -I'+str(ROOT/'sim'),'-Wno-DECLFILENAME','-Wno-UNUSEDSIGNAL','-Wno-UNUSEDPARAM','-Wno-EOFNEWLINE',ROOT/'sim/vendor.vlt',HERE/'sim/local.vlt']
if args.gate:cmd+=['-Wno-UNOPTFLAT'] # Liberty gate feedback, no delays in this functional run.
else:cmd+=['-I'+str(p) for p in includes(v)]+['-D'+d for d in defines(v)]
cmd+=files+[HERE/'sim/main.cpp'];command(cmd,'compile',600)
rows=[];exe=O/'obj/Vminidemo'
def test(name,image,expected,half=5000,extra=(),failure=None,cycles=250000):
 cmd=[str(exe),'--flash',str(image),'--expect-hex',expected.hex(),'--half-period-ps',str(half),'--max-cycles',str(cycles),*map(str,extra)]
 r=subprocess.run(cmd,cwd=ROOT,capture_output=True,timeout=120);log=r.stdout+r.stderr;(O/(name+'.log')).write_bytes(log)
 assert (r.returncode==0)==(failure is None),(name,log)
 if failure:assert failure.encode() in log,(name,log)
 else:
  # Mid-frame reset can produce a partial pre-reset stdout; the decoder's
  # post-reset scoreboard is cleared by reset and checks the exact new stream.
  if '--reset-at' not in extra:assert r.stdout==expected,(name,r.stdout,expected)
  assert b'PASS: UART matched' in log
 row={'name':name,'result':'EXPECTED_FAILURE' if failure else 'PASS','half_ps':half,'command':cmd}
 if failure is None:
  m=re.search(rb'(\d+) SPI words in (\d+) commands, (\d+) adjacent sequential commands, (\d+) cycles; UART complete=(\d+)',log);assert m
  row.update(zip(['spi_words','spi_commands','adjacent_commands','cycles','uart_complete_cycle'],map(int,m.groups())))
 rows.append(row);print(v,kind,name,row['result'],flush=True)
for half in [5000,10000]:test('hello-'+str(half),hello,b'hello ecos\n',half)
test('reject-read-overclock',hello,b'hello ecos\n',4000,failure='SCK exceeds N25Q READ frequency limit')
test('changed-flash',changed,b'HELLO ECOS\n')
test('registers',registers,bytes(expect))
test('receive',rx,bytes([0x61,0xa5]),extra=['--rx-hex','a5'])
test('loopback',loop,bytes([0xa5]))
test('reset-during-uart',hello,b'hello ecos\n',extra=['--reset-at',6000])
test('wrong-output',changed,b'hello ecos\n',failure='differs from expected')
test('unmapped-bus',bad,b'hello ecos\n',failure='SoC bus fault')
test('timeout',hello,b'hello ecos\n',cycles=100,failure='timeout')
test('missing-image',O/'missing.bin',b'hello ecos\n',failure='cannot open')
if v=='general':
 # CSR access uses actual CPU LW/SW; report low bytes through UART SB.
 # LBU is deliberately rejected: the general IP requires aligned words.
 csr=' lui a1,0x10000\n addi a1,a1,256\n'
 # Check low byte of ID, capabilities, READ_CFG, TIMING and TX scratch.
 for off in [0,0x1c,8,12]:csr+=f' lw a2,{off}(a1)\n sb a2,0(a0)\n'
 csr+=' addi a2,zero,0xa5\n sw a2,32(a1)\n lw a2,32(a1)\n sb a2,0(a0)\n'
 image=firmware('flash-csr',init+csr+park);images['flash-csr']=image
 test('flash-csr',image,bytes([0,2,5,0,0xa5]))
 image=firmware('flash-csr-bad-byte',init+' lui a1,0x10000\n addi a1,a1,256\n lbu a2,0(a1)\n'+park)
 images['flash-csr-bad-byte']=image;test('flash-csr-bad-byte',image,b'',failure='SoC bus fault')
 image=firmware('flash-csr-reserved',init+' lui a1,0x10000\n addi a1,a1,256\n lw a2,80(a1)\n'+park)
 images['flash-csr-reserved']=image;test('flash-csr-reserved',image,b'',failure='SoC bus fault')
tracked=[*files,HERE/'sim/main.cpp',HERE/'sim/local.vlt',pathlib.Path(__file__),HERE/'common.py',HERE/'sim/spi_flash_model.h',ROOT/'sim/spi_flash_model.h',ROOT/'sim/vendor.vlt',ROOT/'sw/link.ld',ROOT/'sw/hello.S',*images.values(),changed,bad,exe]
if not args.gate:tracked+=list(map(pathlib.Path,source_hashes(v)))
(O/'results.json').write_text(json.dumps({'variant':v,'kind':kind,'rows':rows,'files':{str(p):sha(p) for p in tracked}},indent=2)+'\n')
print('SOC_SIM_PASS',v,kind,len(rows),flush=True)
