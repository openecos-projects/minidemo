#!/usr/bin/env python3
"""Audit all supported SoC configurations and render their current parameters."""
import copy,json,re,runpy
from common import *
# Recheck all previous inputs; their source files and scripts stay unchanged.
base_audit=runpy.run_path(str(HERE/'report.py'),run_name='__main__')
load=lambda p:json.loads(pathlib.Path(p).read_text())
def check(files):
 for p,d in files.items():assert sha(p)==d,('Stale result',p)
b=BUILD/'all_oldip';inp=load(b/'inputs.json')
for group in ['sources','flow_sources','constraints','liberties']:check(inp[group])
assert sha(b/'repaired/minidemo.v')==inp['mapped_netlist']
repair=load(b/'repaired/repair_check.json');assert repair['repaired_netlist_sha256']==inp['mapped_netlist']
drive=load(b/'synth/drive_check.json');assert drive['result']=='PASS' and drive['connections_identical']
rows=load(b/'timing.json');assert len(rows)==56
for r in rows:
 assert r['netlist_sha256']==inp['mapped_netlist']
 assert r['constraint_sha256']==sha(HERE/'oldip/constraints'/(r['mode']+'.sdc'))
 assert r['checks']['HOLD']['worst_slack_ns']>=.0499 and r['rule_violations']==0,r
reference=[r for r in rows if r['period_ns']==20];assert len(reference)==14 and all(r['checks']['SETUP']['worst_slack_ns']>=0 for r in reference)
sims={}
for kind in ['rtl','gate']:
 s=load(b/kind/'results.json');check(s['files']);assert len(s['rows'])==12
 assert all(r['result'] in ['PASS','EXPECTED_FAILURE'] for r in s['rows']);sims[kind]=s
for a,z in zip(sims['rtl']['rows'],sims['gate']['rows']):
 assert a['name']==z['name'] and a['result']==z['result']
 for k in ['cycles','uart_complete_cycle','spi_words','spi_commands']:assert a.get(k)==z.get(k),(k,a,z)
m=load(b/'repaired/repaired.json')['modules']['minidemo'];audit=[]
for p in sorted((b/'sta').glob('*/sta.log')):
 block=p.read_text().split('### CHECK_SETUP\n')[1].split('### ')[0]
 for line in block.splitlines():
  ep=line.strip()
  if not ep or ep.startswith('Warning:'):continue
  if ep=='spi_sck':reason='Generated-clock output'
  elif ep=='u_uart_rx_meta/D':reason='Asynchronous UART first stage'
  else:
   name,pin=ep.rsplit('/',1);assert pin=='D' and m['cells'][name]['connections'][pin][0] in ['0','1'],ep
   reason='Constant D; reset checks still timed'
  audit.append({'log':str(p),'endpoint':ep,'reason':reason})
 for warning in [s for s in p.read_text().splitlines() if 'Warning:' in s]:
  assert re.fullmatch(r'Warning: There is 1 output port missing set_output_delay\.|Warning: There are \d+ unconstrained endpoints\.',warning),warning
(b/'constraint_audit.json').write_text(json.dumps(audit,indent=2)+'\n')
limit=load(b/'timing_limit/results.json');check(limit['files'])
bench=load(BUILD/'benchmark_four/results.json');check(bench['files'])
def stat(p):
 d=load(p);m=d.get('design',d['modules']['\\minidemo']);return {'area':m['area'],'cells':m['num_cells']-m['num_cells_by_type'].get('$scopeinfo',0)}
def worst(period,key):return min(r['checks'][key]['worst_slack_ns'] for r in rows if r['mode']=='sta' and r['period_ns']==period)
summary={'mapped':stat(b/'synth/stats.json'),'repaired':stat(b/'repaired/stats.json'),'setup_50_ns':worst(20,'SETUP'),'setup_80_ns':worst(12.5,'SETUP'),'setup_100_ns':worst(10,'SETUP'),'setup_125_ns':worst(8,'SETUP'),'hold_ns':min(r['checks']['HOLD']['worst_slack_ns'] for r in rows if r['mode']=='sta'),
 'passing_mhz':limit['results'][0]['mhz'],'failing_mhz':limit['results'][1]['mhz'],'hello_cycles':sims['rtl']['rows'][0]['uart_complete_cycle'],'test_cycles':sims['rtl']['rows'][0]['cycles'],'simulation_cases':24,'hold_buffers':sum(x.get('stages',0) for x in load(b/'repaired/repairs.json'))}
manifest=load(BUILD/'manifest.json');old_summaries=manifest['summary']
order=['all_oldip',*VARIANTS];summaries={'all_oldip':summary,**old_summaries}
for v in order:summaries[v]['sequential_benchmark']=bench['rows'][v]['rtl']
manifest['variants']['all_oldip']={'inputs':inp,'repair_check':repair,'drive_check':drive,'simulations':sims,'limits':limit,'constraint_audit':audit,'formal':{'result':'NOT_ATTEMPTED'}}
manifest['summary']=summaries;manifest['benchmark']=bench
manifest['scripts']={str(p):sha(p) for p in HERE.glob('*.py')}
manifest['integration_docs']={str(p):sha(p) for p in [HERE/'README.md',HERE/'Makefile']}
(BUILD/'summary.json').write_text(json.dumps(summaries,indent=2)+'\n');(BUILD/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')

(HERE/'REPORT.md').write_text(base_audit['render_configurations'](summaries,manifest['variants']))
print('SOC_REPORT_PASS configs',len(summaries))
