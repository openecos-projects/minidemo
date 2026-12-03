#!/usr/bin/env python3
"""Four-state regression with the unmodified ECOS AT24C04 model."""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,sources,flags,run,sha,tool
out=ROOT/'build/i2c/vendor';out.mkdir(parents=True,exist_ok=True)
files=sources('optimized')+[IP/'sim/vendor_tb.sv',IP/'vendor/model/at24cxxx.sv']
runner_inputs={str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__).resolve(),IP/'eval/common.py']}
before={str(p.relative_to(ROOT)):sha(p) for p in files}
run([tool('iverilog','IVERILOG'),'-g2012','-s','vendor_tb',*flags('optimized'),'-o',out/'test.vvp',*files],out/'compile.log')
rows=[]
for div in [249,62]:
    log=run([tool('vvp','VVP'),out/'test.vvp',f'+divisor={div}'],out/f'{div}.log',timeout=180)
    assert 'I2C_VENDOR_PASS' in log and 'ERROR' not in log,log[-2000:]
    result=next(l for l in log.splitlines() if 'I2C_VENDOR_PASS' in l);print(result,flush=True);rows.append(result)
assert before=={str(p.relative_to(ROOT)):sha(p) for p in files}
(out/'results.json').write_text(json.dumps({'result':'PASS','sources':before,'runner_inputs':runner_inputs,'rows':rows,
    'scope':'Unmodified AT24C04 functional model in Icarus; specify timing checks are not credited. Independent pin tests enforce digital timing.'},indent=2)+'\n')
