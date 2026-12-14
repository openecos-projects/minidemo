#!/usr/bin/env python3
"""Reboot while an external Flash data transaction is outstanding."""
import argparse,hashlib,json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
from project_env import cross_prefix

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('--profile',choices=['rtl','gate'],default='rtl');a=p.parse_args()
 out=ROOT/'build/wdg/reset_stress'/a.profile;out.mkdir(parents=True,exist_ok=True)
 firmware=ROOT/'sw/rv32/main.c';source=firmware.read_text()
 old='wdg_write(1,0);wdg_write(3,128);wdg_write(0,5);\n        for(;;){}'
 assert source.count(old)==1
 source=source.replace(old,'wdg_write(1,0);wdg_write(3,128);wdg_write(0,5);\n        for(;;)(void)*(volatile uint32_t *)0x30000000u;')
 (out/'main.c').write_text(source)
 model=ROOT/'sim/spi_flash_model.h';host=ROOT/'sim/rv32/main.cpp'
 # SPI reads may legally terminate early on reset. Admit exactly one abort in
 # the armed WDG window; retain every SCK/CS/MOSI timing check and full UART checks.
 text=model.read_text().replace('uint64_t reads = 0;', 'bool abort_allowed=false;unsigned aborts=0;unsigned abort_edges=0;\n    uint64_t reads = 0;')
 old_check='            if (edges < data_start + 32 || ((edges - data_start) % 32) != 0)\n                throw std::runtime_error("incomplete SPI flash read: edges=" +\n                    std::to_string(edges) + " data_start=" + std::to_string(data_start));'
 assert old_check in text
 text=text.replace(old_check,'            if (edges < data_start + 32 || ((edges - data_start) % 32) != 0) {\n                if (!abort_allowed)throw std::runtime_error("unarmed SPI abort");\n                ++aborts;abort_edges=edges;\n            }')
 (out/'flash.h').write_text(text)
 text=host.read_text().replace('"../../sim/spi_flash_model.h"','"flash.h"').replace('"../../ip/i2c/sim/i2c_bus.h"','"'+str(ROOT/'ip/i2c/sim/i2c_bus.h')+'"')
 text=text.replace('            dut.reset=cycle<12;', '            dut.reset=cycle<12;\n            flash.abort_allowed=uart.output.find("WDG timeout armed\\n")!=std::string::npos && uart.output.find("WDG reboot PASS") == std::string::npos;')
 text=text.replace('                    dut.final();return 0;', '                    if(flash.aborts!=1 || flash.abort_edges==0)throw std::runtime_error("missing/excess reset abort");\n                    std::printf("FLASH_ABORT_COVERED count=%u edges=%u\\n",flash.aborts,flash.abort_edges);\n                    dut.final();return 0;')
 (out/'host.cpp').write_text(text)
 input_list=[]
 def fl(path):
  input_list.append(path)
  for line in path.read_text().splitlines():
   line=line.split('//')[0].strip()
   if line.startswith('-f '):fl(ROOT/line[3:])
   elif line and not line.startswith(('+','#')):input_list.append(ROOT/line)
 fl(ROOT/'rtl/rv32_soc.f')
 command=['verilator','--cc','--exe','--build','-j','4','--top-module','rv32_soc','--assert','-Wno-fatal','--Mdir',str(out/'obj')]
 if a.profile=='rtl':
  files=[ROOT/'ip/sram/sim/cx55_sram_model.sv'];command+=['--no-timing','--timescale-override','1ns/1ps',"-GSRAM_SIM_MODEL=1'b1",'-CFLAGS','-std=c++17','-f','rtl/rv32_soc.f']
 else:
  mem=ROOT/'lib/sram/ics55_ecos_sram_512x32_m4_vt2_ports/ics55_ecos_sram_512x32_m4_vt2_ports.v'
  files=[ROOT/'build/rv32_soc/gate/soc.v',ROOT/'build/rv32_soc/gate/cells.v',mem]
  command+=['--timing','--timescale','1ns/1ps','-DTX_TIMING_UNIT',str(ROOT/'sim/rv32/sram_vendor.vlt'),'-MAKEFLAGS','CXX=/usr/bin/g++ LINK=/usr/bin/g++','-CFLAGS','-std=c++20 -DECOS_TIMED_SRAM']
 command+=list(map(str,files))+[str(out/'host.cpp')]
 subprocess.run(command,cwd=ROOT,stdout=(out/'build.log').open('w'),stderr=subprocess.STDOUT,check=True)
 binary=out/'obj/Vrv32_soc'
 snapshot={'sources':{str(x):sha(x) for x in input_list+files}}
 inputs=[ROOT/'ip/bootrom/tools/image.py',Path(__file__).resolve(),firmware,model,host,ROOT/'ip/i2c/sim/i2c_bus.h',ROOT/'sw/rv32/start.S',ROOT/'sw/rv32/link.ld',ROOT/'build/rv32_soc/muldiv_vectors.h',out/'main.c',out/'host.cpp',out/'flash.h',binary]
 hashes={str(p):sha(p) for p in inputs};rows=[]
 for half in ([5000,3333] if a.profile=='rtl' else [3333]):
  divisor=round(1e12/(2*half*16*115200));bits=round(1e12/(2*half*115200));elf=out/f'firmware_{half}.elf';image=elf.with_suffix('.bin')
  cmd=[cross_prefix()+'gcc','-march=rv32imc','-mabi=ilp32','-O2','-ffreestanding','-fno-builtin','-I'+str(ROOT/'build/rv32_soc'),f'-DUART_DLL={divisor}',
   '-msmall-data-limit=0','-nostdlib','-nostartfiles','-Wl,--no-relax,-T,sw/rv32/link.ld',ROOT/'sw/rv32/start.S',out/'main.c','-lgcc','-o',elf]
  subprocess.run(list(map(str,cmd)),cwd=ROOT,check=True)
  subprocess.run([sys.executable,str(ROOT/'ip/bootrom/tools/image.py'),'pack-elf',str(elf),'--out',str(image)],check=True)
  r=subprocess.run([str(binary),str(image),'8100',str(half),str(bits)],cwd=ROOT,capture_output=True,text=True,timeout=3600)
  text=r.stdout+r.stderr;log=out/f'{half}.log';log.write_text(text)
  assert r.returncode==0 and all(s in text for s in ['WDG reboot PASS','Software reboot PASS','SOC_RV32_PASS','FLASH_ABORT_COVERED count=1']),text[-2000:]
  rows.append(dict(half_period_ps=half,image_sha256=sha(image),elf_sha256=sha(elf),log_sha256=sha(log)))
  print('WDG_FLASH_RESET_STRESS_PASS',a.profile,half,flush=True)
 assert hashes=={str(p):sha(p) for p in inputs}
 (out/'results.json').write_text(json.dumps(dict(status='PASS',inputs=hashes,system_sources=snapshot['sources'],tests=rows),indent=2)+'\n')
if __name__=='__main__':main()
