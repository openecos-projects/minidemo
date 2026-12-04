#!/usr/bin/env python3
"""Fail closed on stale Timer simulation, proof and seven-corner PPA evidence."""
import json,re,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,sha,std_lib_dir

def current(mapping):
 for n,h in mapping.items():
  p=Path(n);p=p if p.is_absolute() else ROOT/p
  assert sha(p)==h,n

def main():
 reports={}
 def report(name):
  p=ROOT/'build/timer'/name;reports[str(p.relative_to(ROOT))]=sha(p);return json.loads(p.read_text())
 subprocess.run(['sha256sum','-c','SHA256SUMS'],cwd=IP/'vendor',check=True,stdout=subprocess.DEVNULL)
 d=report('legacy/results.json');current(d['inputs']);assert d['status']=='REPRODUCED'
 assert sha(ROOT/'build/timer/legacy/obj/Vecos_timer')==d['binary_sha256']
 cases=['opt0_w32_20','opt5_w32_20','opt5_w8_4','opt5_w1_1','opt5_w32_20_level','opt5_w32_20_clear','opt5_w32_20_capture','gate']
 cycles=0
 for name in cases:
  d=report(f'sim/{name}/results.json');current(d['inputs']);assert len(d['tests'])==2
  negative=any(name.endswith('_'+n) for n in ['level','clear','capture'])
  assert d['status']==('FAIL_EXPECTED' if negative else 'PASS')
  assert sha(ROOT/f'build/timer/sim/{name}/obj/Vecos_timer')==d['binary_sha256']
  for r in d['tests']:
   p=ROOT/f'build/timer/sim/{name}/{r["seed"]}.log';assert sha(p)==r['log_sha256'] and p.read_text()==r['log']
   assert ('TIMER_FAIL scoreboard' in r['log']) if negative else ('TIMER_PASS' in r['log'])
   if not negative:cycles+=int(re.search(r'cycles=(\d+)',r['log'])[1])
 for name in ['equivalence','mapped_equivalence']:
  d=report(name+'/results.json');current(d['inputs']);assert d['status']=='PASS' and d['opt']==5
  assert sha(ROOT/f'build/timer/{name}/prove.log')==d['log_sha256']
  assert sha(ROOT/f'build/timer/{name}/prove.ys')==d['config_sha256']
  assert 'Equivalence successfully proven!' in (ROOT/f'build/timer/{name}/prove.log').read_text()
 ppa={}
 for name in ['legacy','reference','optimized']:
  d=report(f'eval/{name}_closed/results.json');current(d['sources']);current(d['runner_inputs'])
  assert sha(IP/'constraints/core.sdc')==d['sdc_sha256']
  assert sha(ROOT/f'build/timer/eval/{name}_closed/synth.ys')==d['synth_script_sha256']
  assert sha(ROOT/f'build/timer/eval/{name}_closed/mapped.v')==d['netlist_sha256']
  assert len(d['corners'])==7
  for lib,h in d['libs'].items():assert sha(std_lib_dir()/lib)==h
  for r in d['corners']:assert r['setup_ns']>0 and r['hold_ns']>=.025 and r['rule_violations']==0
  ppa[name]={k:d[k] for k in ['area_um2','cells','estimated_setup_period_ns']}
 assert ppa['optimized']['estimated_setup_period_ns']<ppa['reference']['estimated_setup_period_ns']
 result=dict(status='PASS_TIMER',reports=reports,ppa=ppa,scoreboard_cycles=cycles,negative_tests=6,validator_sha256=sha(__file__),
  scope='Standalone Timer: independent model, original bug reproduction, RTL and repaired mapped equivalence, seven-corner pre-layout STA; no SoC or physical signoff')
 (ROOT/'build/timer/acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
 print('TIMER_ACCEPTANCE_PASS',json.dumps(ppa),'cycles',cycles)
if __name__=='__main__':main()
