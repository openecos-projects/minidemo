#!/usr/bin/env python3
"""Measure identical APB read workloads for legacy and the accepted reader."""
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'build/flash_acceptance/performance';OUT.mkdir(parents=True,exist_ok=True)
rows=[]
for variant,mhz in [('legacy',25),('legacy',50),('fast',25),('fast',50),('fast',62.5),('fast',90),('fast',108)]:
    for warmup in [0,20]:
        half=math.ceil(250000/mhz)
        cmd=[str(ROOT/f'build/spi_unit_{variant}/Vspi_flash'),str(half),'5000',str(warmup)]
        p=subprocess.run(cmd,cwd=ROOT,capture_output=True,text=True,timeout=60)
        log=p.stdout+p.stderr;(OUT/f'{variant}_{mhz:g}_{warmup}.log').write_text(log)
        assert p.returncode==0 and 'PASS' in log,log
        pairs=dict(re.findall(r'(\w+)=([0-9.]+)',log));assert 'warmup_cycles' in pairs
        metrics={k:float(v) for k,v in pairs.items()}
        sys_mhz=500000/half
        row={'variant':variant,'nominal_spi_mhz':mhz,'actual_sys_mhz':sys_mhz,'metrics':metrics,
             'first_total_cycles':metrics['first_access']+1,
             'first_us':(metrics['first_access']+1)/sys_mhz,
             'sequential_us':metrics['sequential_cycles_per_word']/sys_mhz,
             'random_us':(metrics['random_access_mean']+1)/sys_mhz,
             'sequential_MB_s':4*sys_mhz/metrics['sequential_cycles_per_word'],
             'command':cmd}
        rows.append(row);print(variant,mhz,'warmup',warmup,'first',row['first_us'],'seq',row['sequential_us'],'random',row['random_us'],flush=True)
manifest={'rtl_sha256':hashlib.sha256((ROOT/'rtl/spi_fast/spi_flash.v').read_bytes()).hexdigest(),
          'unit_test_sha256':hashlib.sha256((ROOT/'sim/spi_unit.cpp').read_bytes()).hexdigest(),'results':rows,
          'scope':'APB SETUP+ACCESS read service time. No CPU request/arbitration or software/UART time; MB/s is decimal.'}
(OUT/'summary.json').write_text(json.dumps(manifest,indent=2)+'\n')
