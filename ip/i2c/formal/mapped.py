#!/usr/bin/env python3
"""Prove the final repaired CX55 netlist against generic optimized RTL."""
from pathlib import Path
import json,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,flags,sources,snapshot,run,tool,sha,std_lib_dir
out=ROOT/'build/i2c/mapped_equivalence';out.mkdir(parents=True,exist_ok=True)
net=ROOT/'build/i2c/eval/optimized_closed/mapped.v'
report=json.loads(net.with_name('results.json').read_text());assert report['sources']==snapshot('optimized') and report['netlist_sha256']==sha(net)
tt=std_lib_dir()/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib';cells=out/'cells.v'
run([tool('yosys'),'-Q','-T','-p',f'read_liberty -ignore_miss_func {tt}; write_verilog -noattr {cells}'],out/'cells.log')
commands=['read_verilog -sv -DSYNTHESIS '+' '.join(flags('optimized')+list(map(str,sources('optimized')))),
    'hierarchy -check -top ecos_i2c','synth -flatten -noabc -top ecos_i2c','rename ecos_i2c gold',
    f'read_verilog {cells} {net}','rename ecos_i2c gate','proc','flatten gold gate','clk2fflogic','opt_clean',
    'equiv_make gold gate equiv','hierarchy -top equiv','equiv_simple','equiv_induct -seq 8','equiv_status -assert']
script=out/'prove.ys';script.write_text('\n'.join(commands)+'\n')
log=run([tool('yosys'),'-Q','-T','-s',script],out/'prove.log',timeout=300)
assert 'Equivalence successfully proven!' in log
(out/'results.json').write_text(json.dumps({'result':'PASS','sources':snapshot('optimized'),
    'netlist_sha256':sha(net),'lib_sha256':sha(tt),'log_sha256':sha(out/'prove.log'),
    'runner_inputs':{str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__).resolve(),IP/'eval/common.py']},
    'script_sha256':sha(script),'scope':'Generic RTL to final repaired mapping; actual Liberty functions, no SDF.'},indent=2)+'\n')
print('I2C_MAPPED_EQUIVALENCE_PASS')
