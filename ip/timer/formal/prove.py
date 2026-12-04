#!/usr/bin/env python3
import json,sys,argparse
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,run,sha,tool,std_lib_dir
p=argparse.ArgumentParser();p.add_argument('--gate',action='store_true');p.add_argument('--opt',type=int,default=5);a=p.parse_args()
out=ROOT/'build/timer'/('mapped_equivalence' if a.gate else 'equivalence');out.mkdir(parents=True,exist_ok=True)
rtl=IP/'rtl/ecos_timer.sv';inputs=[rtl,Path(__file__).resolve(),IP/'eval/common.py'];commands=[]
for name,opt in [('gold',a.opt if a.gate else 0),('gate',a.opt)]:
 if name=='gate' and a.gate:
  net=ROOT/'build/timer/eval/optimized_closed/mapped.v';lib=std_lib_dir()/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib';inputs += [net,lib]
  commands += [f'read_liberty -ignore_miss_func {lib}',f'read_verilog {net}']
 else:commands += [f'read_verilog -sv {rtl}',f'chparam -set OPT {opt} ecos_timer']
 commands += ['hierarchy -top ecos_timer','synth -flatten -noabc -top ecos_timer','clk2fflogic','opt_clean',f'rename ecos_timer {name}',f'design -stash {name}']
commands += ['design -reset','design -copy-from gold -as gold gold','design -copy-from gate -as gate gate','equiv_make gold gate equiv','hierarchy -top equiv','equiv_simple','equiv_induct -seq 8','equiv_status -assert']
if a.gate:
 cells=out/'cells.v'
 run([tool('yosys'),'-Q','-T','-p',f'read_liberty -ignore_miss_func {lib}; write_verilog -noattr {cells}'],out/'cells.log')
 commands=[f'read_verilog -sv {rtl}',f'chparam -set OPT {a.opt} ecos_timer',
 'synth -flatten -noabc -top ecos_timer','rename ecos_timer gold',
 f'read_verilog {cells} {net}','rename ecos_timer gate','proc','flatten gold gate','clk2fflogic','opt_clean',
 'equiv_make gold gate equiv','hierarchy -top equiv','equiv_simple','equiv_induct -seq 8','equiv_status -assert']
before={str(p):sha(p) for p in inputs};script=out/'prove.ys';script.write_text('\n'.join(commands)+'\n')
log=run([tool('yosys'),'-Q','-T','-s',script],out/'prove.log',timeout=300);assert 'Equivalence successfully proven!' in log
assert before=={str(p):sha(p) for p in inputs}
(out/'results.json').write_text(json.dumps(dict(status='PASS',inputs=before,log_sha256=sha(out/'prove.log'),config_sha256=sha(script),opt=a.opt),indent=2)+'\n');print('TIMER_EQUIVALENCE_PASS',a.gate)
