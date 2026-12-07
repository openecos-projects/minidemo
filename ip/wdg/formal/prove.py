#!/usr/bin/env python3
import json,sys,argparse
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,run,sha,tool,std_lib_dir
p=argparse.ArgumentParser();p.add_argument('--gate',action='store_true');p.add_argument('--opt',type=int,default=2);a=p.parse_args()
out=ROOT/'build/wdg'/('mapped_equivalence' if a.gate else 'equivalence');out.mkdir(parents=True,exist_ok=True)
rtl=IP/'rtl/ecos_wdg.sv';inputs=[rtl,Path(__file__).resolve(),IP/'eval/common.py'];commands=[]
# Prove the precomputed terminal threshold invariant on the actual RTL first.
if not a.gate:
 original=rtl
 instrumented=out/'threshold.sv'
 source=rtl.read_text().replace('output wire pready,pslverr,reset_req','output wire pready,pslverr,reset_req,formal_limit_ok')
 source=source.replace('endmodule',"assign formal_limit_ok=(limit==(compare-1'b1));\nendmodule")
 instrumented.write_text(source)
 lemma=out/'threshold.ys'
 lemma.write_text(f'read_verilog -sv {instrumented}\nchparam -set OPT {a.opt} ecos_wdg\nprep -top ecos_wdg\nasync2sync\nopt_clean\nsat -seq 4 -tempinduct -set-at 1 resetn 0 -prove formal_limit_ok 1 -verify\n')
 lemma_log=run([tool('yosys'),'-Q','-T','-s',lemma],out/'threshold.log',timeout=120)
 assert 'Induction step proven: SUCCESS!' in lemma_log
 constrained=out/'constrained.sv'
 constrained.write_text(original.read_text().replace('endmodule',"always @* assume(limit==(compare-1'b1));\nendmodule"))
 inputs += [instrumented,lemma,constrained]
 rtl=constrained

for name,opt in [('gold',a.opt if a.gate else 0),('gate',a.opt)]:
 if name=='gate' and a.gate:
  net=ROOT/'build/wdg/eval/optimized_closed/mapped.v';lib=std_lib_dir()/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib';inputs += [net,lib]
  commands += [f'read_liberty -ignore_miss_func {lib}',f'read_verilog {net}']
 else:commands += [f'read_verilog -formal -sv {rtl}',f'chparam -set OPT {opt} ecos_wdg']
 commands += ['hierarchy -top ecos_wdg','synth -flatten -noabc -top ecos_wdg','clk2fflogic','opt_clean',f'rename ecos_wdg {name}',f'design -stash {name}']
commands += ['design -reset','design -copy-from gold -as gold gold','design -copy-from gate -as gate gate','equiv_make gold gate equiv','hierarchy -top equiv','equiv_simple','equiv_induct -seq 8 -set-assumes','equiv_status -assert']
if a.gate:
 cells=out/'cells.v'
 run([tool('yosys'),'-Q','-T','-p',f'read_liberty -ignore_miss_func {lib}; write_verilog -noattr {cells}'],out/'cells.log')
 commands=[f'read_verilog -formal -sv {rtl}',f'chparam -set OPT {a.opt} ecos_wdg',
 'synth -flatten -noabc -top ecos_wdg','rename ecos_wdg gold',
 f'read_verilog {cells} {net}','rename ecos_wdg gate','proc','flatten gold gate','clk2fflogic','opt_clean',
 'equiv_make gold gate equiv','hierarchy -top equiv','equiv_simple','equiv_induct -seq 8 -set-assumes','equiv_status -assert']
before={str(p):sha(p) for p in inputs};script=out/'prove.ys';script.write_text('\n'.join(commands)+'\n')
log=run([tool('yosys'),'-Q','-T','-s',script],out/'prove.log',timeout=300);assert 'Equivalence successfully proven!' in log
assert before=={str(p):sha(p) for p in inputs}
(out/'results.json').write_text(json.dumps(dict(status='PASS',inputs=before,log_sha256=sha(out/'prove.log'),config_sha256=sha(script),threshold_log_sha256=None if a.gate else sha(out/"threshold.log"),opt=a.opt),indent=2)+'\n');print('WDG_EQUIVALENCE_PASS',a.gate)
