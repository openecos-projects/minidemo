#!/usr/bin/env python3
"""Reproduce final CX55 synthesis, IO repair and seven-corner OpenSTA sweep."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import tool

import argparse
import concurrent.futures
from pathlib import Path
import shutil
import subprocess
import sys
from run import DEFAULT_LIBERTY

ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--sta',default=tool('sta', 'OPENSTA'))
p.add_argument('--jobs',type=int,default=3)
a=p.parse_args()
def execute(cmd):
    subprocess.run([str(x) for x in cmd],cwd=ROOT,check=True)
execute([sys.executable,'eval/yosys/fast/run.py','--sck-target-mhz','108',
         '--buffer-load-ff','15','--out-dir','eval/yosys/out/fast_read_final'])
execute([sys.executable,'eval/yosys/fast/repair_io.py'])
def corner(lib):
    tag=lib.stem.removeprefix('ics55_LLSC_H7CR_').removesuffix('_nldm')
    execute([sys.executable,'eval/yosys/opensta/run_sta.py','--sta',a.sta,
             '--liberty',lib,'--out-dir','eval/yosys/out/corners_io/'+tag,
             '--variants','fast_read_io','--frequencies-mhz','90,94,96,108',
             '--io-models','n25q_model,n25q_board'])
with concurrent.futures.ThreadPoolExecutor(max_workers=a.jobs) as pool:
    list(pool.map(corner,sorted(DEFAULT_LIBERTY.parent.glob('*nldm.lib'))))
execute([sys.executable,'eval/yosys/opensta/run_sta.py','--sta',a.sta,
         '--liberty',DEFAULT_LIBERTY.with_name('ics55_LLSC_H7CR_ss_cworst_1p08_m40_nldm.lib'),
         '--out-dir','eval/yosys/out/boundary','--variants','fast_read_io',
         '--frequencies-mhz','93,93.3,93.4','--io-models','n25q_board'])
print('Timing sweep complete. Run make strict-test before accepting this RTL/netlist.')
