#!/usr/bin/env python3
"""Validate exact-source PLIC acceptance; never bless historical artifacts."""
import json,sys,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,sha,std_lib_dir
out=ROOT/'build/plic';reports={}
def report(name):
 p=out/name;d=json.loads(p.read_text());reports[str(p.relative_to(ROOT))]=sha(p)
 for key in ['inputs','runner_inputs','sources']:
  for n,v in d.get(key,{}).items():assert sha(ROOT/n)==v,n
 return d
subprocess.run(['sha256sum','-c',str(IP/'vendor/SHA256SUMS')],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
results=[]
for name in ['sim0','sim1','sim2','gate','tie','decay']:
 d=report(name+'/results.json');expected='FAIL_EXPECTED' if name in ['tie','decay'] else 'PASS'
 assert d['status']==expected
 assert sha(out/name/'obj/Vecos_plic')==d['binary_sha256']
 assert (out/name/'test.log').read_text().strip()==d['result']
 if expected=='PASS':results.append(d['result'])
assert len(set(results))==1 and 'cycles=250634 claims=2179' in results[0]
legacy=report('legacy/results.json');assert legacy['status']=='EXPECTED_LIMITATION_REPRODUCED'
for name in ['equivalence','mapped_equivalence']:
 d=report(name+'/results.json');assert d['status']=='PASS'
 assert sha(out/name/'prove.log')==d['log_sha256']
 assert 'Equivalence successfully proven!' in (out/name/'prove.log').read_text()
ppa={}
for name in ['legacy','reference','optimized']:
 directory='eval/'+name+'_closed/';d=report(directory+'results.json')
 assert sha(out/directory/'mapped.v')==d['netlist_sha256']
 assert sha(IP/'constraints/core.sdc')==d['sdc_sha256']
 for n,v in d['libs'].items():assert sha(std_lib_dir()/n)==v,n
 assert len(d['corners'])==7 and all(r['setup_ns']>=0 and r['hold_ns']>=0.025 and r['rule_violations']==0 for r in d['corners'])
 ppa[name]={k:d[k] for k in ['cells','area_um2','estimated_setup_period_ns']}
(out/'acceptance.json').write_text(json.dumps(dict(status='PASS_PLIC',reports=reports,ppa=ppa,validator_sha256=sha(__file__)),indent=2)+'\n')
print('PLIC_ACCEPTANCE_PASS',ppa)
