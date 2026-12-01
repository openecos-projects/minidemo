#!/usr/bin/env python3
"""Rebuild all acceptance evidence; stop on any failure, publish report last."""
from pathlib import Path
import shutil
import subprocess
import sys
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'build/flash_acceptance';OUT.mkdir(parents=True,exist_ok=True)
def execute(command,log):
    print('RUN',' '.join(command),flush=True)
    with (OUT/log).open('w') as f:
        subprocess.run(command,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,check=True)
z3=OUT/'tools/z3/usr/bin/z3'
if not shutil.which('z3') and not z3.exists():
    tools=OUT/'tools';tools.mkdir(exist_ok=True)
    subprocess.run(['apt-get','download','z3'],cwd=tools,check=True)
    package=sorted(tools.glob('z3_*_amd64.deb'))[-1]
    subprocess.run(['dpkg-deb','-x',str(package),str(tools/'z3')],check=True)
execute([sys.executable,'eval/yosys/fast/evaluate.py'],'standalone_sta.log')
execute(['make','test','spi-test','SPI_VARIANT=legacy'],'legacy.log')
execute(['make','test','spi-test','lint','SPI_VARIANT=fast'],'verilator.log')
execute(['make','soc-test'],'soc_rtl.log')
execute(['make','console-test'],'console_rtl.log')
execute([sys.executable,'sim/spi_regression.py'],'verilator_regression.log')
execute([sys.executable,'sim/vendor_regression.py'],'vendor.log')
execute([sys.executable,'sim/acceptance/run.py'],'acceptance.log')
execute([sys.executable,'sim/acceptance/equivalence.py'],'equivalence.log')
execute(['yosys','-Q','-T','-s','eval/yosys/fast/check_buffer_equivalence.ys'],'buffer_equivalence.log')
shutil.copy2(OUT/'buffer_equivalence.log',ROOT/'eval/yosys/out/fast_read_io/equivalence.log')
execute([sys.executable,'sim/acceptance/sdf.py'],'sdf_run.log')
execute([sys.executable,'sim/acceptance/formal.py'],'formal_run.log')
execute([sys.executable,'backend/evaluate.py'],'soc_backend.log')
execute(['make','soc-gate-test'],'soc_gate.log')
execute(['make','console-gate-test'],'console_gate.log')
execute([sys.executable,'sim/acceptance/frequency.py'],'frequency.log')
execute([sys.executable,'sim/acceptance/performance.py'],'performance.log')
execute([sys.executable,'eval/yosys/fast/report.py'],'standalone_report.log')
execute([sys.executable,'sim/acceptance/report.py'],'report.log')
print('ACCEPTANCE PASSED; see sim/acceptance/REPORT.md')
