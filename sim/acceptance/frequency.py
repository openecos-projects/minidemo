#!/usr/bin/env python3
"""Measure separate full-SoC and standalone-SPI pre-layout frequency bounds."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[2] / "tools"))
from project_env import tool

import concurrent.futures
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from backend.run import LIBDIR,OUT as BACKEND_OUT,sta_case
from eval.yosys.opensta.run_sta import run_one,DEFAULT_LIBERTY
OUT=ROOT/'build/flash_acceptance'
soc=OUT/'soc_frequency';soc.mkdir(parents=True,exist_ok=True)
rows=[]
for lib in sorted(LIBDIR.glob('*nldm.lib')):
    for period in [8.0,1000/130,1000/132]:
        rows.append(sta_case(BACKEND_OUT/'repaired/minidemo.v',lib,period,'sta',soc))
(soc/'summary.json').write_text(json.dumps(rows,indent=2)+'\n')
spi=OUT/'spi_frequency';spi.mkdir(exist_ok=True)
def case(args):
    lib,f=args
    r=run_one(tool('sta', 'OPENSTA'),lib,f,'fast_read_io','n25q_board',spi/lib.stem)
    r['corner']=lib.stem;return r
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    rows=list(pool.map(case,[(l,f) for l in sorted(DEFAULT_LIBERTY.parent.glob('*nldm.lib')) for f in [94.5,95,95.2,95.3,95.4]]))
(spi/'summary.json').write_text(json.dumps(rows,indent=2)+'\n')
