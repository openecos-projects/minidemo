#!/usr/bin/env python3
"""Confirm adjacent 10 ps passing/failing whole-SoC STA points at all corners."""
import argparse,importlib.util,json,math
from common import *
a=argparse.ArgumentParser();a.add_argument('variant',choices=VARIANTS);v=a.parse_args().variant
spec=importlib.util.spec_from_file_location('soc_flow',ROOT/'backend/run.py');f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)
f.HERE=HERE/'general' if v=='general' else HERE
B=BUILD/v;rows=json.loads((B/'timing.json').read_text());nominal=[r for r in rows if r['mode']=='sta' and r['period_ns']==10]
# The nominal critical path in each of these mappings is a full-SYS-period
# CPU-to-APB register path. This estimate is verified, not accepted by formula.
wns=min(r['checks']['REG_SETUP']['worst_slack_ns'] for r in nominal)
passing=math.ceil((10-wns)*100)/100;periods=[passing,round(passing-.01,2)];results=[]
for period in periods:
 rs=[f.sta_case(B/'repaired/minidemo.v',lib,period,'sta',B/'timing_limit') for lib in sorted(LIBDIR.glob('*nldm.lib'))]
 results.append({'period_ns':period,'mhz':1000/period,'setup_ns':min(r['checks']['SETUP']['worst_slack_ns'] for r in rs),'hold_ns':min(r['checks']['HOLD']['worst_slack_ns'] for r in rs),'rule_violations':sum(r['rule_violations'] for r in rs),'corners':rs})
assert results[0]['setup_ns']>=0 and results[1]['setup_ns']<0,results
assert all(r['hold_ns']>=.0499 and r['rule_violations']==0 for r in results)
files=[pathlib.Path(__file__),B/'repaired/minidemo.v',B/'timing.json',f.HERE/'constraints/sta.sdc',ROOT/'backend/run.py']
(B/'timing_limit/results.json').write_text(json.dumps({'results':results,'files':{str(p):sha(p) for p in files}},indent=2)+'\n')
print('SOC_LIMIT_PASS',v,[(r['mhz'],r['setup_ns']) for r in results],flush=True)
