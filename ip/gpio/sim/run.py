#!/usr/bin/env python3
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,sources,sha,run,tool,std_lib_dir
p=argparse.ArgumentParser();p.add_argument('--gate',action='store_true');p.add_argument('--opt',type=int,default=4);p.add_argument('--fault',choices=['none','lost','clear','mux'],default='none');p.add_argument('--width',type=int,choices=[1,8,16,32],default=32);p.add_argument('--iof-reset',type=int);a=p.parse_args();a.iof_reset=((1<<a.width)-1) if a.iof_reset is None else a.iof_reset
out=ROOT/'build/gpio'/('gate' if a.gate else (f'sim{a.opt}' if a.fault=='none' else a.fault));out=out if a.width==32 else out.with_name(out.name+f'_w{a.width}_r{a.iof_reset}');out.mkdir(parents=True,exist_ok=True)
rtl=sources('optimized');flags=[]
if a.gate:
 lib=std_lib_dir()/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib'
 run([tool('yosys'),'-Q','-T','-p',f'read_liberty -ignore_miss_func {lib}; write_verilog -noattr {out}/cells.v'],out/'cells.log')
 rtl=[ROOT/'build/gpio/eval/optimized_closed/mapped.v',out/'cells.v'];flags=[]
else:flags=['-GOPT='+str(a.opt),'-GWIDTH='+str(a.width),'-GIOFCFG_RESET_VAL='+str(a.iof_reset)]
if a.fault!='none':
 text=rtl[0].read_text()
 if a.fault=='lost':text=text.replace('(pending & ~clear_bits) | event_bits','(pending & ~clear_bits) | (irq_o ? 0 : event_bits)')
 elif a.fault=='clear':text=text.replace('(pending & ~clear_bits) | event_bits','(pending | event_bits) & ~clear_bits')
 else:text=text.replace('select0=iofcfg & ~pinmux','select0=iofcfg & pinmux')
 assert text!=rtl[0].read_text()
 (out/'mutant.sv').write_text(text);rtl=[out/'mutant.sv']
inputs=rtl+[IP/'sim/main.cpp',Path(__file__).resolve(),IP/'eval/common.py'];before={str(p.relative_to(ROOT)):sha(p) for p in inputs}
run([tool('verilator'),'--cc','--exe','--build','-j','4','--top-module','ecos_gpio','--assert','--no-timing','-Wno-fatal',*flags,'--Mdir',out/'obj','-CFLAGS',f'-std=c++17 -DGPIO_WIDTH={a.width} -DGPIO_RESET={a.iof_reset}u',*rtl,IP/'sim/main.cpp'],out/'build.log')
import subprocess
proc=subprocess.run([str(out/'obj/Vecos_gpio')],capture_output=True,text=True,timeout=180)
log=proc.stdout+proc.stderr;(out/'test.log').write_text(log)
if a.fault=='none':assert proc.returncode==0 and 'GPIO_PASS' in log,log
else:assert proc.returncode!=0 and 'GPIO_FAIL scoreboard' in log,log
assert before=={str(p.relative_to(ROOT)):sha(p) for p in inputs}
(out/'results.json').write_text(json.dumps(dict(status='PASS' if a.fault=='none' else 'FAIL_EXPECTED',inputs=before,result=log.strip(),binary_sha256=sha(out/'obj/Vecos_gpio')),indent=2)+'\n');print(log)
