import os,sys,subprocess,struct,json,zlib,shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
root=Path(__file__).resolve().parents[3];base=root/'ip/bootrom'
import argparse
p=argparse.ArgumentParser();p.add_argument('--out',type=Path,default=root/'build/bootrom/recovery');p.add_argument('--gate',type=Path,help='Backend verification directory with soc.v/cells.v');p.add_argument('--cases',nargs='+')
p.add_argument('--jobs',type=int,choices=range(1,9),default=1,help='Independent single-threaded simulations')
args=p.parse_args();out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(root/'sim/rv32'));from build import build,sha,validate_binary
sys.path.insert(0,str(base/'tools'));from image import pack_elf,inspect
sys.path.insert(0,str(root/'tools'));from project_env import cross_prefix,tool
start='''.section .text.start,"ax"
.global _start
_start:
li sp,0x80010000
call main
1: j 1b
'''
code='''#include <stdint.h>
#define UART ((volatile uint8_t *)0x10000000u)
volatile uint32_t initialized=0x12345678u;
volatile uint32_t zeroes[8];
void main(void){UART[3]=0x80;UART[0]=54;UART[1]=0;UART[3]=3;UART[1]=0;UART[2]=7;
const char*s="RECOVERY APP PASS\\n";
if(initialized!=0x12345678u)s="DATA FAIL\\n";
for(unsigned i=0;i<8;i++)if(zeroes[i])s="BSS FAIL\\n";
while(*s){while(!(UART[5]&0x20)){}UART[0]=*s++;}for(;;){} }
'''
(out/'start.S').write_text(start);(out/'app.c').write_text(code)
link=(root/'sw/rv32/link.ld').read_text().replace("ENTRY(ram_start)","ENTRY(_start)");(out/'link.ld').write_text(link)
cc=cross_prefix();elf=out/'app.elf'
command=[cc+'gcc','-march=rv32ic','-mabi=ilp32','-Os','-ffreestanding','-fno-builtin','-msmall-data-limit=0','-nostdlib','-nostartfiles',f'-Wl,--no-relax,-T,{out}/link.ld',str(out/'start.S'),str(out/'app.c'),'-o',str(elf)]
build(elf,command,'firmware')
packet=pack_elf(elf)
good=out/'good.bin';good.write_bytes(packet);blank=out/'blank.bin';blank.write_bytes(b'\xff'*32)
command=[tool('verilator'),'--cc','--exe','--build','-j','2','--top-module','rv32_soc','--assert','-Wno-fatal','--Mdir',str(out/'obj'),'--x-initial','unique','--x-assign','unique']
rom=root/'lib/rom/ics55_ecos_rom_1024x32_m8_b1_vt1_ports'
runtime_inputs=[]
if args.gate:
    gate=args.gate.resolve()
    sys.path.insert(0,str(base/'sim'));from verilator_model import generate
    adapter=generate(out/'rom_model_verilator.v')
    command+=['--timing','--timescale','1ns/1ps','-DTX_TIMING_UNIT',str(root/'sim/rv32/sram_vendor.vlt'),'-MAKEFLAGS','CXX=/usr/bin/g++ LINK=/usr/bin/g++','-CFLAGS','-std=c++20 -DECOS_TIMED_SRAM',str(gate/'soc.v'),str(gate/'cells.v'),str(root/'lib/sram/ics55_ecos_sram_512x32_m4_vt2_ports/ics55_ecos_sram_512x32_m4_vt2_ports.v'),str(adapter)]
    runtime_inputs=[rom/(rom.name+'.romcode'),rom/(rom.name+'.v'),base/'sim/verilator_model.py']
else:
    command+=['--no-timing','--timescale-override','1ns/1ps',"-GSRAM_SIM_MODEL=1'b1",'-CFLAGS','-std=c++17','-f','rtl/rv32_soc.f','ip/sram/sim/cx55_sram_model.sv']
command.append(str(base/'sim/recovery.cpp'))
binary=out/'obj/Vrv32_soc';build(binary,command,'vendor' if args.gate else 'rtl',runtime_inputs)
cases=[('valid_flash',packet,packet,0),('blank_flash',b'\xff'*32,packet,0),('strap',packet,packet,0)]
cases.extend((name,packet,packet,0) for name in ['strap_43','strap_44'])
def header_change(index,value):
    result=bytearray(packet);struct.pack_into('<I',result,4*index,value);struct.pack_into('<I',result,28,zlib.crc32(result[:28]));return bytes(result)
bad_header=bytearray(packet);bad_header[28]^=1
bad_payload=bytearray(packet);bad_payload[-1]^=1
cases.extend([('flash_header_crc',bad_header,packet,0),('flash_payload_crc',bad_payload,packet,0),('oversize',b'\xff'*32,header_change(2,32772)[:32],1),('entry',b'\xff'*32,header_change(5,1)[:32],1),('stack_bounds',b'\xff'*32,header_change(4,28672)[:32],1),('header_crc',b'\xff'*32,bad_header[:32],1),('payload_crc',b'\xff'*32,bad_payload,1),('truncated_header',b'\xff'*32,packet[:12],1),('truncated_payload',b'\xff'*32,packet[:-8],1),('framing',b'\xff'*32,packet[:8],1)])
for count in [1,2,3]:
    cases.append((f'truncated_magic_{count}',b'\xff'*32,packet[:count],1))
for index in range(4):
    cases.append((f'framing_magic_{index}',b'\xff'*32,packet[:index+1],1))
for name in ['framing_full','framing_full_shift','framing_gap_shift']:
    cases.append((name,blank.read_bytes(),packet,1))
# The old transfer cannot be recalled from a serial adapter. Include a
# partial prefix and even an entire valid frame in the rejected suffix.
for name,tail in [('queued_prefix',b'E'),('queued_embedded',packet),('queued_delayed_tail',b'ECOS')]:
    cases.append((name,blank.read_bytes(),bad_header[:32]+tail,1))
cases.append(('idle_timeout',b'\xff'*32,packet,0))
if args.cases:
    assert set(args.cases)<={c[0] for c in cases}, 'Unknown recovery case'
def simulate(case):
    name,flash,first,errors=case
    image=out/(name+'_flash.bin');image.write_bytes(flash);first_path=out/(name+'_packet.bin');first_path.write_bytes(first)
    r=subprocess.run([str(binary),str(image),str(first_path),str(good),name,str(errors)],cwd=rom if args.gate else root,text=True,capture_output=True,timeout=3600 if args.gate else 900)
    log=out/(name+'.log');log.write_text(r.stdout+r.stderr)
    assert not r.returncode and 'BOOT_RECOVERY_PASS' in r.stdout and 'Error_Message' not in r.stdout and 'Warning_Message' not in r.stdout,log.read_text()
    print(r.stdout.splitlines()[-1],flush=True)
    return {'name':name,'log_sha256':sha(log),'flash_sha256':sha(image),'packet_sha256':sha(first_path)}

with ThreadPoolExecutor(max_workers=args.jobs) as pool:
    rows=list(pool.map(simulate,[c for c in cases if not args.cases or c[0] in args.cases]))
assert rows,"No scenarios selected"
validate_binary(binary);validate_binary(elf)
(out/'results.json').write_text(json.dumps({'status':'PASS','profile':'gate' if args.gate else 'rtl','driver_sha256':sha(Path(__file__)),'image_tool_sha256':sha(base/'tools/image.py'),'tests':rows,'binary_sha256':sha(binary),'compile_manifest_sha256':sha(binary.with_name(binary.name+'.manifest.json'))},indent=2)+'\n')
