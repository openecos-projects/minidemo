#!/usr/bin/env python3
"""Validate native N55 push-pull behavior against its transistor model."""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,run,sha,tool
out=ROOT/'build/gpio/pads';out.mkdir(parents=True,exist_ok=True)
files=[ROOT/'lib/vendor/icsIOA_N55_3P3.v',ROOT/'sim/asic/pbmux_functional.v',IP/'sim/pad_tb.sv',ROOT/'rtl/gpio_pad.sv']
runner_inputs={str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__).resolve(),IP/'eval/common.py']}
before={str(p.relative_to(ROOT)):sha(p) for p in files}
adapter=out/'adapter.v'
adapter.write_text(files[1].read_text().replace('module P65_1233_PBMUX (','module P65_1233_PBMUX_functional ('))
(out/'wrapper.sv').write_text(files[3].read_text().replace('P65_1233_PBMUX u_pad','P65_1233_PBMUX_functional u_pad'))
run([tool('iverilog','IVERILOG'),'-g2012','-s','gpio_pad_tb','-o',out/'pad.vvp',files[0],adapter,files[2],out/'wrapper.sv'],out/'compile.log')
log=run([tool('vvp','VVP'),out/'pad.vvp','+bus_conflict_off'],out/'test.log')
assert 'GPIO_PAD_EQUIVALENCE_PASS 32' in log,log
assert before=={str(p.relative_to(ROOT)):sha(p) for p in files}
(out/'results.json').write_text(json.dumps({'result':'PASS','sources':before,'runner_inputs':runner_inputs,'log':log},indent=2)+'\n')
print(log)
