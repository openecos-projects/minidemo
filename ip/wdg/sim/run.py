#!/usr/bin/env python3
import argparse,json,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,run,sha,tool,std_lib_dir
p=argparse.ArgumentParser();p.add_argument('--opt',type=int,default=2);p.add_argument('--cw',type=int,default=32);p.add_argument('--pw',type=int,default=20);p.add_argument('--gate',action='store_true');p.add_argument('--fault',choices=['none','level','clear','feed'],default='none');a=p.parse_args()
name='gate' if a.gate else f'opt{a.opt}_w{a.cw}_{a.pw}';name+=('_'+a.fault if a.fault!='none' else '')
out=ROOT/'build/wdg/sim'/name;out.mkdir(parents=True,exist_ok=True)
rtl=IP/'rtl/ecos_wdg.sv';inputs=[rtl,Path(__file__).resolve(),IP/'sim/main.cpp',IP/'eval/common.py'];flags=[f'-GOPT={a.opt}',f'-GCW={a.cw}',f'-GPW={a.pw}'];files=[rtl]
if a.fault!='none':
 s=rtl.read_text();old,new={'level':('rtc_sync&&!rtc_prev','rtc_sync'),'clear':('(pending&&!(rd&&addr==4))||timeout_event','(pending||timeout_event)&&!(rd&&addr==4)'),'feed':('(addr==6&&pwdata[0])',"(addr==6&&1'b0)")}[a.fault]
 assert old in s;s=s.replace(old,new);(out/'mutant.sv').write_text(s);files=[out/'mutant.sv'];inputs+=files
if a.gate:
 lib=std_lib_dir()/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib';cells=out/'cells.v'
 run([tool('yosys'),'-Q','-T','-p',f'read_liberty -ignore_miss_func {lib}; write_verilog -noattr {cells}'],out/'cells.log')
 files=[ROOT/'build/wdg/eval/optimized_closed/mapped.v',cells];flags=[];inputs+=files+[lib]
hashes={str(f):sha(f) for f in inputs}
run([tool('verilator'),'--cc','--exe','--build','-j','4','--assert','--no-timing','-Wno-fatal','--top-module','ecos_wdg',*flags,'--Mdir',out/'obj','-CFLAGS',f'-std=c++17 -DCW={a.cw} -DPW={a.pw}',*files,IP/'sim/main.cpp'],out/'build.log')
rows=[]
for seed in [240612,123456789]:
 proc=subprocess.run([str(out/'obj/Vecos_wdg'),str(seed)],text=True,capture_output=True,timeout=120);log=proc.stdout+proc.stderr;(out/f'{seed}.log').write_text(log)
 assert (proc.returncode==0 and 'WDG_PASS' in log) if a.fault=='none' else (proc.returncode!=0 and 'WDG_FAIL' in log),log
 rows.append(dict(seed=seed,log=log,log_sha256=sha(out/f'{seed}.log')));print(name,log.strip(),flush=True)
assert hashes=={str(f):sha(f) for f in inputs}
(out/'results.json').write_text(json.dumps(dict(status='PASS' if a.fault=='none' else 'FAIL_EXPECTED',inputs=hashes,tests=rows,binary_sha256=sha(out/'obj/Vecos_wdg')),indent=2)+'\n')
