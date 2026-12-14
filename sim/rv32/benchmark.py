#!/usr/bin/env python3
"""Measure SRAM/Flash execution, memory, M operations and software IRQ latency."""
import argparse,json,os,re,subprocess,sys
from pathlib import Path
from build import build,sha,validate_binary
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
from project_env import cross_prefix
sys.path.insert(0,str(ROOT/'ip/bootrom/tools'))
from image import pack_elf

def expected():
    mask=0xffffffff;x=1
    for _ in range(256):x^=(x<<13)&mask;x^=x>>17;x^=(x<<5)&mask
    values={'sram_alu':x,'flash_alu':x};data=[i*17+3 for i in range(2048)];x=0
    for i in range(1024):
        v=data[i];x=((x+v) if v&1 else (x^v))&mask
    values['branch']=x;x=0
    for i in range(1024):
        p=(i*509)&2047;data[p]=(data[p]+i)&mask;x^=data[p]
    values['memory']=x;x=1
    for i in range(256):x=(x*(i|3)+i)&mask
    values['multiply']=x
    values['divide']=sum((0xdeadbeef^(i*0x10203))//((i&15)+3) for i in range(256))&mask
    values['flash_data']=sum(((i*0x01010101)^0x12345678)&mask for i in range(256))&mask
    values['software_irq']=1
    return values

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,default=ROOT/'build/rv32_soc/benchmark');args=parser.parse_args()
    out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    linker=(ROOT/'sw/rv32/link.ld').read_text().replace('    .text : {','    .flashbench 0x30020000 : { *(.flashbench) } > FLASH\n    .text : {')
    (out/'link.ld').write_text(linker)
    cc=cross_prefix();elf=out/'firmware.elf'
    compile=[cc+'gcc','-march=rv32imc','-mabi=ilp32','-O2','-ffreestanding','-fno-builtin','-msmall-data-limit=0','-nostdlib','-nostartfiles',f'-Wl,--no-relax,-T,{out}/link.ld,-Map,{out}/firmware.map','sw/rv32/start.S','sw/bench/main.c','-lgcc','-o',str(elf)]
    build(elf,compile,'firmware')
    image=out/'flash.bin';image.write_bytes(pack_elf(elf))
    raw=bytearray(image.read_bytes());assert len(raw)<0x30000
    if len(raw)<0x10400:raw.extend(b'\xff'*(0x10400-len(raw)))
    for i in range(256):raw[0x10000+4*i:0x10004+4*i]=(((i*0x01010101)^0x12345678)&0xffffffff).to_bytes(4,'little')
    image.write_bytes(raw)
    flags='-std=c++17';soc=(ROOT/'rtl/rv32_soc.sv').read_text()
    if 'i2c_scl_i' in soc:flags+=' -DBENCH_HAS_I2C'
    if 'gpio_i' in soc:flags+=' -DBENCH_HAS_GPIO'
    command=[os.environ.get('VERILATOR','verilator'),'--cc','--exe','--build','-j','2','--top-module','rv32_soc','--assert','--no-timing','--timescale-override','1ns/1ps','-Wno-fatal',"-GSRAM_SIM_MODEL=1'b1",'--Mdir',str(out/'obj'),'-CFLAGS',flags,'-f','rtl/rv32_soc.f','ip/sram/sim/cx55_sram_model.sv',str(ROOT/'sim/rv32/benchmark.cpp')]
    binary=out/'obj/Vrv32_soc';build(binary,command,'rtl')
    result=subprocess.run([str(binary),str(image)],text=True,capture_output=True,timeout=180)
    (out/'run.log').write_text(result.stdout+result.stderr)
    assert not result.returncode and 'BENCH_HOST_PASS' in result.stdout,result.stdout+result.stderr
    rows={name:{'cycles':int(c,16),'retired':int(r,16),'value':int(v,16)} for name,c,r,v in re.findall(r'^BENCH (\w+) ([0-9a-f]{8}) ([0-9a-f]{8}) ([0-9a-f]{8})$',result.stdout,re.M)}
    assert {name:r['value'] for name,r in rows.items()}==expected(),rows
    assert all(0<r['cycles']<10000000 for r in rows.values())
    assert rows['flash_alu']['retired']==rows['sram_alu']['retired'],'Execution-location comparison changed instruction count'
    assert rows['sram_alu']['retired']>1000
    counters={k:int(v) for k,v in re.findall(r'(\w+)=(\d+)',result.stdout.split('BENCH_HOST_PASS ')[1])}
    for row in rows.values():
        row['time_us_at_100mhz']=row['cycles']/100
        row['ipc']=row['retired']/row['cycles']
    validate_binary(binary);validate_binary(elf)
    evidence=[ROOT/'ip/bootrom/tools/image.py',Path(__file__),ROOT/'sw/rv32/link.ld',out/'link.ld',elf,image,out/'run.log',binary.with_name(binary.name+'.manifest.json'),elf.with_name(elf.name+'.manifest.json')]
    report={'status':'PASS_REFERENCE_RESULTS','sys_mhz':100,'spi_mhz':50,'workloads':rows,'host':counters,'evidence':{str(p):sha(p) for p in evidence},'scope':'Behavioral SRAM, strict Flash pin timing, cycle/instret measured inside firmware. UART reporting lies outside workload timing; call and counter-read overhead is included. Software IRQ latency includes trap entry software.'}
    (out/'results.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report['workloads'],indent=2));print(counters)
if __name__=='__main__':main()
