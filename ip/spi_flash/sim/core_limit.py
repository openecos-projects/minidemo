#!/usr/bin/env python3
"""Refine the seven-corner prelayout setup boundary using the final netlist."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import tool

import hashlib,json,os,pathlib,re,subprocess
P=pathlib.Path(__file__).resolve().parents[1];B=P/'build';OUT=B/'core_limit';OUT.mkdir(exist_ok=True)
inputs=json.loads((B/'synth/inputs.json').read_text())
base=json.loads((B/'synth/timing.json').read_text())
net=B/'synth/mapped.v';sdc=P/'constraints/core.sdc'
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert digest(net)==inputs['netlist_sha256'] and digest(sdc)==inputs['sdc_sha256']
libs=[pathlib.Path(n) for n in inputs['liberties']]
files=[net,sdc,pathlib.Path(__file__),*libs];snapshot={str(p):digest(p) for p in files}
for lib in libs:assert digest(lib)==inputs['liberties'][str(lib)]
periods=sorted({r['period_ns'] for r in base})
good=lambda p:all(r['setup_ns']>=0 for r in base if r['period_ns']==p)
hi=min(p for p in periods if good(p));lo=max(p for p in periods if p<hi and not good(p))
rows=[]
while hi-lo>0.01:
    period=round((lo+hi)/2,6);batch=[]
    for lib in libs:
        name=lib.stem+'_'+str(period);tcl=OUT/(name+'.tcl')
        tcl.write_text(f'''read_liberty {{{lib}}}
read_verilog {{{net}}}
link_design spi_flash_ip
set PCLK_PERIOD {period}
source {{{sdc}}}
report_checks -path_delay max -group_count 1 -digits 4
report_checks -path_delay min -group_count 1 -digits 4
puts "VIOLATIONS"
report_check_types -all_violators
exit
''')
        r=subprocess.run([os.environ.get('OPENSTA',tool('sta', 'OPENSTA')),'-exit',str(tcl)],capture_output=True,text=True,timeout=60)
        log=r.stdout+r.stderr;(OUT/(name+'.log')).write_text(log)
        assert not r.returncode and 'Error:' not in log,log[-3000:]
        slack=re.findall(r'(-?\d+\.\d+)\s+slack \((?:MET|VIOLATED)\)',log);assert len(slack)==2
        row={'corner':lib.stem,'period_ns':period,'setup_ns':float(slack[0]),'hold_ns':float(slack[1]),
             'max_transition_violations':len(re.findall(r'\(VIOLATED\)',log.split('VIOLATIONS',1)[1]))}
        assert row['hold_ns']>=0 and row['max_transition_violations']==0,row
        rows.append(row);batch.append(row)
    worst=min(r['setup_ns'] for r in batch)
    print('CORE_LIMIT period_ns',period,'worst_setup_ns',worst,flush=True)
    if worst>=0:hi=period
    else:lo=period
assert snapshot=={str(p):digest(p) for p in files}
(OUT/'results.json').write_text(json.dumps({'files':snapshot,'results':rows,'passing_period_ns':hi,'failing_period_ns':lo,
 'scope':'Prelayout core screening with ideal clocks, no package/board signoff.'},indent=2)+'\n')
print('CORE_LIMIT_PASS passing_MHz',1000/hi,'failing_MHz',1000/lo,flush=True)
