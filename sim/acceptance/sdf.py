#!/usr/bin/env python3
"""Pre-layout SDF simulation with foundry specify/UDP models and strict pins.

Icarus applies path delays but does not implement all $setuphold/$recrem checks.
OpenSTA is therefore still required for cell setup/hold/recovery/removal.
"""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[2] / "tools"))
from project_env import tool

import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from sdf_envelope import convert
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'eval/yosys/fast'))
from run import DEFAULT_LIBERTY

OUT=ROOT/'build/flash_acceptance/sdf';OUT.mkdir(parents=True,exist_ok=True)
MODEL=ROOT/'sim/vendor/n25q'
NET=ROOT/'eval/yosys/out/fast_read_io/mapped_netlist.v'
CELLS=DEFAULT_LIBERTY.parents[2]/'verilog/ics55_LLSC_H7CR.v'
IVL=os.environ.get('IVERILOG',tool('iverilog', 'IVERILOG'))
VVP=os.environ.get('VVP',str(Path(IVL).with_name('vvp')))
STA=tool('sta', 'OPENSTA')
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for name,src in [('data.vmf',ROOT/'build/vendor_flash/data.vmf'),('sfdp.vmf',MODEL/'sfdp.vmf')]:shutil.copy2(src,OUT/name)
cmd=[IVL,'-g2012','-gspecify','-ginterconnect','-Tmax','-s','flash_tb','-DGATE_NETLIST','-DSDF_TEST','-Pflash_tb.GATE=1',
     '-I'+str(MODEL),'-o',str(OUT/'gate.vvp'),str(ROOT/'sim/acceptance/flash_tb.sv'),str(NET),str(CELLS),str(MODEL/'code/N25Qxxx.v')]
r=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True)
(OUT/'compile.log').write_text(r.stdout+r.stderr)
assert r.returncode==0,r.stderr[-3000:]

def run(lib):
    corner=lib.stem.removeprefix('ics55_LLSC_H7CR_').removesuffix('_nldm')
    raw_sdf=OUT/(corner+'.raw.sdf')
    sdf=OUT/(corner+'.sdf')
    tcl=OUT/(corner+'.tcl')
    tcl.write_text(f'''read_liberty {{{lib}}}
read_verilog {{{NET}}}
link_design spi_flash
create_clock -name PCLK -period 10 [get_ports pclk]
set_input_transition 0.1 [all_inputs]
set_load 0.05 [all_outputs]
set_propagated_clock [all_clocks]
write_sdf -digits 6 {{{raw_sdf}}}
exit
''')
    r=subprocess.run([STA,'-exit',str(tcl)],capture_output=True,text=True,cwd=ROOT)
    (OUT/(corner+'-sta.log')).write_text(r.stdout+r.stderr)
    assert r.returncode==0 and 'Error:' not in r.stdout
    normalized,arc_audit=convert(raw_sdf.read_text())
    sdf.write_text(normalized)
    assert '(IOPATH' in sdf.read_text()
    rows=[]
    for scenario in [0,1]:
        name=corner+('_reset' if scenario else '_data')
        cmd=[VVP,str(OUT/'gate.vvp'),'+sdf='+str(sdf),'+half_ps=5000',f'+scenario={scenario}',
             '+seed=20261124','+random_reads=256','+reset_offsets=164','+phase_count=4','+width_count=2']
        r=subprocess.run(cmd,cwd=OUT,capture_output=True,text=True,timeout=300)
        log=r.stdout+r.stderr;path=OUT/(name+'.log');path.write_text(log)
        bad=re.search(r'WARNING|ERROR|Error:|VIOLATION|FATAL|warning:|error:|Unable to match|Unable to find|SDF WARNING',log)
        summary=re.search(r'ACCEPT_PASS .*',log)
        assert r.returncode==0 and summary and not bad,(name,log[-3000:],bad.group() if bad else None)
        rows.append({'name':name,'summary':summary[0],'command':cmd,'sdf_sha256':digest(sdf),
                     'arc_audit':arc_audit,'log_sha256':digest(path)})
        print('PASS',name,summary[0],flush=True)
    return rows
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    results=[r for group in pool.map(run,sorted(DEFAULT_LIBERTY.parent.glob('*nldm.lib'))) for r in group]
(OUT/'summary.json').write_text(json.dumps({'rtl_sha256':digest(ROOT/'rtl/spi_fast/spi_flash.v'),
    'netlist_sha256':digest(NET),'foundry_verilog_sha256':digest(CELLS),'results':results,
    'limit':'Pre-layout cell path delays; no CTS/SPEF/pads. Icarus timing checks are incomplete; use OpenSTA too.'},indent=2)+'\n')
print('ALL',len(results),'SDF CASES PASSED')
