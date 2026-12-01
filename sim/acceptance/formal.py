#!/usr/bin/env python3
"""Build a multiclock formal model and run bounded safety checks with Z3."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'build/flash_acceptance/formal';OUT.mkdir(parents=True,exist_ok=True)
z3=shutil.which('z3') or str(ROOT/'build/flash_acceptance/tools/z3/usr/bin/z3')
env=os.environ.copy();env['PATH']=str(Path(z3).parent)+os.pathsep+env['PATH']
ys=OUT/'build.ys'
ys.write_text(f'''read_verilog -formal -sv {ROOT/'rtl/spi_fast/spi_flash.v'} {ROOT/'sim/acceptance/formal.sv'}
prep -top flash_formal -flatten
clk2fflogic
opt_clean
check -assert
write_smt2 -wires {OUT/'model.smt2'}
''')
def run(cmd,name,timeout=600):
    with (OUT/name).open('w') as f:
        r=subprocess.run(cmd,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,env=env,timeout=timeout)
    if r.returncode:raise RuntimeError(f'{name}: '+(OUT/name).read_text()[-2500:])
run(['yosys','-Q','-T','-s',str(ys)],'build.log')
for name,options in [('bmc',['-t','64']),('cover',['-c','-t','64'])]:
    run(['yosys-smtbmc','-s','z3','--unroll','--presat',*options,'--dump-vcd',str(OUT/(name+'.vcd')),str(OUT/'model.smt2')],name+'.log',900)
    assert 'Status: PASSED' in (OUT/(name+'.log')).read_text()
manifest={'rtl_sha256':hashlib.sha256((ROOT/'rtl/spi_fast/spi_flash.v').read_bytes()).hexdigest(),
          'steps':64,'step_unit':'half PCLK','method':'bounded startup/reset safety with initial reset plus one arbitrary-position, 1..15 half-cycle reset pulse; not unbounded induction or full transaction/liveness proof',
          'harness_sha256':hashlib.sha256((ROOT/'sim/acceptance/formal.sv').read_bytes()).hexdigest()}
(OUT/'summary.json').write_text(json.dumps(manifest,indent=2)+'\n')
print('FORMAL bounded safety and cover passed')
