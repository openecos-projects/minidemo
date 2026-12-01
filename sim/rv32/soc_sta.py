#!/usr/bin/env python3
"""Evaluate real macro paths and SPI external timings for the RV32 SoC."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[2] / "tools"))
from project_env import tool

import json
from pathlib import Path
import re
import subprocess
from soc_synth import ROOT, OUT, LIBDIR, NAME, MEM

PAIRS={
    'typ_tt_1p2_25':'tt1p2v25cctyp',
    'ss_cworst_1p08_m40':'ss1p08vm40ccmax',
    'ss_rcworst_1p08_125':'ss1p08v125ccmax',
    'ff_rcbest_1p32_m40':'ff1p32vm40ccmin',
    'ff_cbest_1p32_125':'ff1p32v125ccmin',
}
STA=tool('sta', 'OPENSTA')


def main():
    rows=[]
    for corner,memcorner in PAIRS.items():
        for period in [10.,8.,6.666667]:
            tag=f'{corner}_{period:g}';tcl=OUT/(tag+'.tcl')
            text=[f'read_liberty {{{LIBDIR/("ics55_LLSC_H7CR_"+corner+"_nldm.lib")}}}',
                  f'read_liberty {{{MEM/(NAME+"_"+memcorner+".lib")}}}',
                  f'read_verilog {{{OUT/"soc.v"}}}','link_design rv32_soc',
                  f'set SYS_PERIOD_NS {period}',f'source {{{ROOT/"backend/rv32/sta.sdc"}}}',
                  'puts "CHECK_SETUP"','check_setup -verbose',
                  'puts "SETUP"','report_checks -path_delay max -group_count 8 -digits 4',
                  'puts "HOLD"','report_checks -path_delay min -group_count 8 -digits 4',
                  'puts "PERIOD"','report_check_types -min_period -verbose -digits 4',
                  'puts "RULES"','report_check_types -all_violators -digits 4',
                  'puts "UNCONSTRAINED"','report_checks -unconstrained -group_count 5','exit']
            tcl.write_text('\n'.join(text)+'\n')
            r=subprocess.run([STA,'-exit',str(tcl)],cwd=ROOT,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=240)
            log=r.stdout;(OUT/(tag+'.log')).write_text(log)
            if r.returncode or re.search(r'(^|\n)Error:',log):raise RuntimeError(log[-2000:])
            row={'corner':corner,'period_ns':period}
            for key,end in [('SETUP','HOLD'),('HOLD','PERIOD')]:
                block=log.split(key+'\n')[-1].split(end+'\n')[0]
                vals=[float(v) for v in re.findall(r'(-?\d+\.\d+)\s+slack \(',block)]
                if not vals:raise RuntimeError('missing paths')
                row[key.lower()+'_ns']=min(vals)
            row['rule_violations']=log.split('RULES\n')[-1].split('UNCONSTRAINED\n')[0].count('(VIOLATED)')
            row['warnings']=[s for s in log.splitlines() if 'Warning:' in s]
            rows.append(row);print('SOC_STA',row,flush=True)
    (OUT/'sta_results.json').write_text(json.dumps(rows,indent=2)+'\n')


if __name__=='__main__':main()
