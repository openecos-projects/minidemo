#!/usr/bin/env python3
import argparse,json,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,run,sha,tool,std_lib_dir
p=argparse.ArgumentParser();p.add_argument('--opt',type=int,default=9);p.add_argument('--width',type=int,default=16);p.add_argument('--gate',action='store_true');p.add_argument('--fault',choices=['none','irq','clear','duty'],default='none');a=p.parse_args()
name='gate' if a.gate else f'opt{a.opt}_w{a.width}';name+=('_'+a.fault if a.fault!='none' else '')
out=ROOT/'build/pwm/sim'/name;out.mkdir(parents=True,exist_ok=True)
rtl=IP/'rtl/ecos_pwm.sv';inputs=[rtl,Path(__file__).resolve(),IP/'sim/main.cpp',IP/'eval/common.py'];flags=[f'-GOPT={a.opt}',f'-GW={a.width}'];files=[rtl]
if a.fault!='none':
 s=rtl.read_text();old,new={'irq':('enabled&&tick&&terminal&&ctrl[0]','enabled&&terminal&&ctrl[0]'),'clear':('(pending&&!clear_bit)||event_bit','(pending||event_bit)&&!clear_bit'),'duty':('next_count>=next_cr0','next_count>next_cr0')}[a.fault]
 assert old in s;s=s.replace(old,new);(out/'mutant.sv').write_text(s);files=[out/'mutant.sv'];inputs+=files
if a.gate:
 lib=std_lib_dir()/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib';cells=out/'cells.v'
 run([tool('yosys'),'-Q','-T','-p',f'read_liberty -ignore_miss_func {lib}; write_verilog -noattr {cells}'],out/'cells.log')
 files=[ROOT/'build/pwm/eval/optimized_closed/mapped.v',cells];flags=[];inputs+=files+[lib]
hashes={str(f):sha(f) for f in inputs}
run([tool('verilator'),'--cc','--exe','--build','-j','4','--assert','--no-timing','-Wno-fatal','--top-module','ecos_pwm',*flags,'--Mdir',out/'obj','-CFLAGS',f'-std=c++17 -DW={a.width}',*files,IP/'sim/main.cpp'],out/'build.log')
rows=[]
for seed in [240612,123456789]:
 proc=subprocess.run([str(out/'obj/Vecos_pwm'),str(seed)],text=True,capture_output=True,timeout=120);log=proc.stdout+proc.stderr;(out/f'{seed}.log').write_text(log)
 assert (proc.returncode==0 and 'PWM_PASS' in log) if a.fault=='none' else (proc.returncode!=0 and 'PWM_FAIL' in log),log
 rows.append(dict(seed=seed,log=log,log_sha256=sha(out/f'{seed}.log')));print(name,log.strip(),flush=True)
assert hashes=={str(f):sha(f) for f in inputs}
(out/'results.json').write_text(json.dumps(dict(status='PASS' if a.fault=='none' else 'FAIL_EXPECTED',inputs=hashes,tests=rows,binary_sha256=sha(out/'obj/Vecos_pwm')),indent=2)+'\n')
