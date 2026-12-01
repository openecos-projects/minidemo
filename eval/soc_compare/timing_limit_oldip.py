#!/usr/bin/env python3
"""Bracket the legacy whole-SoC timing limit, including its earlier MISO capture."""
import importlib.util,json,math
from oldip_common import *
spec=importlib.util.spec_from_file_location('soc_flow',ROOT/'backend/run.py');f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f);f.HERE=HERE/'oldip'
B=BUILD/'all_oldip';initial=json.loads((B/'timing.json').read_text());corners=sorted(LIBDIR.glob('*nldm.lib'))
def checks(rs):return {'setup_ns':min(r['checks']['SETUP']['worst_slack_ns'] for r in rs),'hold_ns':min(r['checks']['HOLD']['worst_slack_ns'] for r in rs),'rule_violations':sum(r['rule_violations'] for r in rs)}
samples={round(p,8):[r for r in initial if r['mode']=='sta' and r['period_ns']==p] for p in {r['period_ns'] for r in initial if r['mode']=='sta'}}
def probe(period):
 key=round(period,8)
 if key not in samples:samples[key]=[f.sta_case(B/'repaired/minidemo.v',lib,period,'sta',B/'timing_limit') for lib in corners]
 return samples[key]
passing=min(p for p,rs in samples.items() if checks(rs)['setup_ns']>=0)
failing=max(p for p,rs in samples.items() if checks(rs)['setup_ns']<0)
assert failing<passing
while passing-failing>.010001:
 # Secant prediction is fast for affine timing budgets. Keep a 10 ps grid,
 # and independently evaluate every corner at each candidate.
 sp=checks(probe(passing))['setup_ns'];sf=checks(probe(failing))['setup_ns']
 guess=round(math.ceil((failing-sf*(passing-failing)/(sp-sf))*100)/100,2)
 guess=min(round(passing-.01,2),max(round(failing+.01,2),guess))
 if checks(probe(guess))['setup_ns']>=0:passing=guess
 else:failing=guess
results=[]
for period in [passing,failing]:
 rs=probe(period);r={'period_ns':period,'mhz':1000/period,**checks(rs),'corners':rs};assert r['hold_ns']>=.0499 and r['rule_violations']==0;r['device_limit_mhz']=108.;results.append(r)
assert results[0]['setup_ns']>=0 and results[1]['setup_ns']<0
files=[pathlib.Path(__file__),HERE/'oldip_common.py',B/'repaired/minidemo.v',B/'timing.json',f.HERE/'constraints/sta.sdc',ROOT/'backend/run.py']
(B/'timing_limit/results.json').write_text(json.dumps({'results':results,'files':{str(p):sha(p) for p in files}},indent=2)+'\n')
print('OLDIP_LIMIT_PASS',[(r['mhz'],r['setup_ns']) for r in results],flush=True)
