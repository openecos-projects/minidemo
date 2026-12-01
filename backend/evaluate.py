#!/usr/bin/env python3
"""Reproduce the two standalone SDC evaluations without changing RTL."""
import json
from pathlib import Path
import subprocess
import sys
from run import OUT, HERE, ROOT, LIBDIR, STA, command, synth, sta_case

synth(10.0)
# Initial assessment under the final SDCs, including the requested 180 MHz
# investigation. No setup/multicycle/hold exception is added to fix violations.
for corner in ['typ_tt_1p2_25','ss_cworst_1p08_m40','ff_rcbest_1p32_m40']:
    lib=LIBDIR/f'ics55_LLSC_H7CR_{corner}_nldm.lib'
    for period in [10.0,8.0,5.555556]:
        sta_case(OUT/'synth/minidemo.v',lib,period,outbase=OUT/'initial')
logs=[]
for corner in ['ff_rcbest_1p32_m40','ff_cbest_1p32_125']:
    lib=LIBDIR/f'ics55_LLSC_H7CR_{corner}_nldm.lib'
    for mode in ['sta','synthesis']:
        t=OUT/f'hold_probe_{corner}_{mode}.tcl'
        t.write_text(f"""read_liberty {{{lib}}}
read_verilog {{{OUT / 'synth/minidemo.v'}}}
link_design minidemo
source {{{HERE / 'constraints' / (mode+'.sdc')}}}
report_checks -path_delay min -group_count 1000 -slack_max 0.015 -digits 4
exit
""")
        logs.append(command([STA,'-exit',t],t.with_suffix('.log')))
(OUT/'hold_probe.log').write_text('\n'.join(logs))
command([sys.executable,HERE/'repair.py'],OUT/'repair.log')
command([sys.executable,HERE/'check_repairs.py'],OUT/'repair_check.log')
for mode in ['synthesis','sta']:
    outbase=OUT/('final_'+mode);rows=[]
    for lib in sorted(LIBDIR.glob('*nldm.lib')):
        rows.append(sta_case(OUT/'repaired/minidemo.v',lib,10.0,mode,outbase))
    (outbase/'summary.json').write_text(json.dumps(rows,indent=2)+'\n')
command([sys.executable,HERE/'report.py'],OUT/'report.log')
print('Finished. Standalone files:',HERE/'constraints/synthesis.sdc',HERE/'constraints/sta.sdc')
