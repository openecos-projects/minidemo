#!/usr/bin/env python3
"""Electrical chip-clock/load experiment, followed by multi-corner hold repair."""
import json
import subprocess
import sys
from soc_synth import ROOT
from chip_synth import CHIP


def run(script,*args):
    subprocess.run([sys.executable,str(ROOT/'sim/rv32'/script),*args],cwd=ROOT,check=True)


def main():
    hold={}
    for iteration in range(8):
        config=CHIP/'hold_repairs.json';config.write_text(json.dumps(hold,indent=2)+'\n')
        run('chip_repair.py','--hold',str(config))
        run('chip_sta.py')
        rows=json.loads((CHIP/'sta_results.json').read_text())['views']
        assert all(r['setup_ns']>=0 and r['rule_violations']==0 for r in rows), 'setup/drive repair requires review'
        cells={c for r in rows for c in r['hold_repair_candidates']}
        if not cells:
            print('CHIP_ELECTRICAL_CLOSE_PASS iterations=',iteration+1,flush=True)
            return
        for cell in sorted(cells):hold[cell]=hold.get(cell,0)+3
        print('CHIP_HOLD_REPAIR',iteration+1,'endpoints=',len(cells),flush=True)
    raise RuntimeError('hold repair did not converge')


if __name__=='__main__':main()
