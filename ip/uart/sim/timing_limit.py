#!/usr/bin/env python3
"""Confirm the all-corner setup limit to a 10 ps interval on each final netlist."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import tool

import hashlib,json,math,pathlib,re,subprocess
P=pathlib.Path(__file__).resolve().parents[1];O=P/'build/timing_limit';O.mkdir(exist_ok=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();rows=[];sources=[pathlib.Path(__file__),P/'constraints/core.sdc'];limits={}
for variant in ('baseline','optimized'):
 B=P/'build'/variant;inputs=json.loads((B/'inputs.json').read_text());base=json.loads((B/'timing.json').read_text())
 critical=max(r['period_ns']-r['setup_ns'] for r in base)
 hi=math.ceil(critical*100)/100;lo=hi-0.01;limits[variant]={'pass_period_ns':hi,'fail_period_ns':lo}
 net=B/'mapped.v';sources+=[net,B/'inputs.json',B/'timing.json'];assert sha(net)==inputs['netlist']
 for libname,digest in inputs['liberties'].items():
  lib=pathlib.Path(libname);assert sha(lib)==digest;sources.append(lib)
  for period in (hi,lo):
   name=variant+'_'+lib.stem+'_'+str(period);t=O/(name+'.tcl');t.write_text(f'''read_liberty {{{lib}}}
read_verilog {{{net}}}
link_design uart_ip
set PCLK_PERIOD {period}
source {{{P}/constraints/core.sdc}}
report_checks -path_delay max -group_count 1 -digits 4
report_checks -path_delay min -group_count 1 -digits 4
puts "VIOLATIONS"
report_check_types -all_violators
exit
''')
   r=subprocess.run([tool('sta', 'OPENSTA'),'-exit',str(t)],capture_output=True,text=True,timeout=60);log=r.stdout+r.stderr;(O/(name+'.log')).write_text(log)
   assert not r.returncode and 'Error:' not in log
   sl=re.findall(r'(-?\d+\.\d+)\s+slack \((?:MET|VIOLATED)\)',log);assert len(sl)==2
   rows.append({'variant':variant,'corner':lib.stem,'period_ns':period,'setup_ns':float(sl[0]),'hold_ns':float(sl[1])})
 for period in (hi,lo):
  worst=min(r['setup_ns'] for r in rows if r['variant']==variant and r['period_ns']==period)
  assert (worst>=0)==(period==hi),(variant,period,worst)
 print('TIMING_LIMIT_PASS',variant,'passing_MHz',1000/hi,'failing_MHz',1000/lo,flush=True)
(O/'results.json').write_text(json.dumps({'files':{str(p):sha(p) for p in sources},'limits':limits,'results':rows},indent=2)+'\n')
