#!/usr/bin/env python3
"""Reproducible pre-layout data-path repair with all five matched PVT corners."""
import json
import subprocess
import sys
from soc_synth import ROOT, OUT


def run(script,*args):
    subprocess.run([sys.executable,str(ROOT/'sim/rv32'/script),*args],cwd=ROOT,check=True)


def main():
    hold={}
    for iteration in range(8):
        config=OUT/'hold_repairs.json';config.write_text(json.dumps(hold,indent=2)+'\n')
        run('soc_repair.py','--hold',str(config))
        run('soc_sta.py','--periods','10')
        rows=json.loads((OUT/'sta_results.json').read_text())
        assert all(r['setup_ns']>=0 and r['rule_violations']==0 for r in rows), 'setup/drive repair requires review'
        cells={c for r in rows for c in r['hold_repair_candidates']}
        if not cells:
            print('SOC_PRELAYOUT_CLOSE_PASS iterations=',iteration+1,flush=True)
            run('soc_sta.py')
            return
        for cell in sorted(cells):hold[cell]=hold.get(cell,0)+3
        print('HOLD_REPAIR',iteration+1,'endpoints=',len(cells),flush=True)
    raise RuntimeError('hold repair did not converge')


if __name__=='__main__':main()
