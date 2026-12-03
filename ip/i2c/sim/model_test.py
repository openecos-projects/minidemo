#!/usr/bin/env python3
"""Check the independent target's sampling-edge timing detector itself."""
import json,sys,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,run,sha,tool
out=ROOT/'build/i2c/model_test';out.mkdir(parents=True,exist_ok=True)
files=[Path(__file__).resolve(),IP/'sim/i2c_bus.h',IP/'sim/model_test.cpp',IP/'eval/common.py']
inputs={str(p.relative_to(ROOT)):sha(p) for p in files}
run([tool('g++'),'-std=c++17','-O2',IP/'sim/model_test.cpp','-o',out/'test'],out/'compile.log')
log=run([out/'test'],out/'test.log');assert log.strip()=='I2C_MODEL_TIMING_PASS cases=6'
negative=out/'negative';negative.mkdir(exist_ok=True)
header=(IP/'sim/i2c_bus.h').read_text()
statement='        // Include an SDA transition coincident with SCL rising in setup checks.\n        if(old_sda!=sda)data_changed=now;\n'
assert header.count(statement)==1
(negative/'i2c_bus.h').write_text(header.replace(statement,''))
(negative/'model_test.cpp').write_bytes((IP/'sim/model_test.cpp').read_bytes())
run([tool('g++'),'-std=c++17','-O2',negative/'model_test.cpp','-o',negative/'test'],negative/'compile.log')
failed=subprocess.run([str(negative/'test')],capture_output=True,text=True,timeout=30)
(negative/'test.log').write_text(failed.stdout+failed.stderr)
assert failed.returncode==1 and 'I2C_MODEL_WRONG_DETECTION setup_ps=0' in failed.stdout
assert all(sha(ROOT/p)==h for p,h in inputs.items())
(out/'results.json').write_text(json.dumps(dict(status='PASS',inputs=inputs,binary_sha256=sha(out/'test'),log_sha256=sha(out/'test.log'),
    negative_control='FAIL_EXPECTED',negative_artifacts={str(p.relative_to(ROOT)):sha(p) for p in [negative/'test',negative/'test.log',negative/'i2c_bus.h',negative/'model_test.cpp']}),indent=2)+'\n')
print(log.strip())
