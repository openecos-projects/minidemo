#!/usr/bin/env python3
"""Source-bound system acceptance after an independently accepted peripheral."""
import argparse,hashlib,json,subprocess,sys
from pathlib import Path
from chip_sta import IOVIEWS, CORNER_CONFIG
ROOT=Path(__file__).resolve().parents[2]
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def current(mapping):
 for n,h in mapping.items():
  p=Path(n);p=p if p.is_absolute() else ROOT/p
  assert sha(p)==h,n

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--ip',choices=['timer','pwm','wdg'],required=True);a=parser.parse_args()
 ips=['i2c','plic','gpio','timer']+(['pwm'] if a.ip in ['pwm','wdg'] else [])+(['wdg'] if a.ip=='wdg' else [])
 reports={}
 def report(name):
  path=ROOT/name;reports[name]=sha(path);return json.loads(path.read_text())
 for ip in ips:
  subprocess.run([sys.executable,f'ip/{ip}/sim/audit.py'],cwd=ROOT,check=True)
  d=report(f'build/{ip}/acceptance.json');assert d['status'] in ['PASS','PASS_'+ip.upper()]
  d=report(f'build/{ip}/mmio/results.json');current(d['sources']);current(d['runner_inputs']);assert d['result']=='PASS'
  assert ip.upper()+'_MMIO_PASS' in d['log']
 d=report('build/gpio/pads/results.json');current(d['sources']);current(d['runner_inputs']);assert d['result']=='PASS'
 pad=report('build/gpio/pad_timing/results.json');current(pad['inputs'])
 assert pad['status']=='PASS_CHARACTERIZATION' and len(pad['views'])==30*len(IOVIEWS)
 assert {r['corner'] for r in pad['views']}==set(IOVIEWS)
 for r in pad['views']:
  prefix=ROOT/'build/gpio/pad_timing'/f"{r['corner']}_{r['external_load_pf']:g}_{r['input_transition_ns']:g}_{r['mode']}"
  assert sha(Path(str(prefix)+'.tcl'))==r['tcl_sha256'] and sha(Path(str(prefix)+'.log'))==r['log_sha256']
  if (r['mode']=='direction' and r['within_load_table'] and r['within_slew_table']) or (r['mode']=='data' and r['external_load_pf']==5):
   assert r['raw_rule_violations']==0
   assert max(r[k]['transition_ns'] for k in ['rise','fall'])<=5
 sta=report('build/rv32_soc/eval/sta_manifest.json');current(sta['synthesis']['sources'])
 assert sha(ROOT/'build/rv32_soc/eval/soc.v')==sta['netlist_sha256']
 assert sha(ROOT/'backend/rv32/sta.sdc')==sta['constraints_sha256']
 rows=report('build/rv32_soc/eval/sta_results.json')
 assert len(rows)==15 and all(r['setup_ns']>=0 and r['hold_ns']>=.025 and r['rule_violations']==0 and r['unconstrained_audited'] for r in rows)
 chip=report('build/rv32_chip/eval/manifest.json');current(chip['inputs'])
 assert chip['soc_sta']==sta and chip['io_count']==19 and chip['sram_count']==32 and chip['pad_configuration_audited']
 assert sha(ROOT/'build/rv32_chip/eval/chip.v')==chip['netlist_sha256']
 cs=report('build/rv32_chip/eval/sta_results.json');current(cs['library_inputs']);assert cs['synthesis']==chip and len(cs['views'])==len(IOVIEWS)
 assert {r['corner'] for r in cs['views']}==set(IOVIEWS) and cs['corner_config_sha256']==sha(CORNER_CONFIG)
 assert cs['runner_sha256']==sha(ROOT/'sim/rv32/chip_sta.py') and cs['constraints_sha256']==sha(ROOT/'backend/rv32/chip_sta.sdc')
 for r in cs['views']:
  assert r['setup_ns']>=0 and r['hold_ns']>=.025 and r['unconstrained_audited']
  assert r['rule_violations_raw']==0 and r['rule_violations']==0
 gate=report('build/rv32_soc/gate/build_manifest.json');current(gate['sources']);assert gate['sta_manifest']==sta
 assert gate['binary_sha256']==sha(ROOT/'build/rv32_soc/gate/obj/Vrv32_soc')
 subprocess.run([sys.executable,'sim/rv32/frequency_audit.py'],cwd=ROOT,check=True)
 freq=report('build/rv32_soc/frequency/acceptance.json');assert freq['status']=='PASS' and freq['functional_tests']==26
 for profile in ['rtl','vendor','chip','gate']:
  d=report(f'build/rv32_soc/frequency/{profile}/results.json');current(d['sources'])
  for row in d['tests']:
   log=(ROOT/f'build/rv32_soc/frequency/{profile}'/f"{row['configuration']['half_period_ps']}_{row['flash_input_delay_ps']}.log").read_text()
   assert 'APB Timer and capture PASS' in log
   if a.ip in ['pwm','wdg']:assert 'PWM capture loopback PASS' in log
   if a.ip=='wdg':
    for marker in ['WDG feed PASS','WDG reboot PASS','Software reboot PASS']:assert marker in log
 subprocess.run([sys.executable,'sim/rv32/peripheral_audit.py'],cwd=ROOT,check=True)
 d=report('build/rv32_soc/peripheral_acceptance.json');assert d['status']=='PASS'
 if a.ip=='wdg':
  for profile,periods in [('rtl',{5000,3333}),('gate',{3333})]:
   d=report(f'build/wdg/reset_stress/{profile}/results.json');current(d['inputs']);current(d['system_sources'])
   assert d['status']=='PASS' and {r['half_period_ps'] for r in d['tests']}==periods
   for row in d['tests']:
    directory=ROOT/f'build/wdg/reset_stress/{profile}';half=row['half_period_ps']
    for file,key in [(f'{half}.log','log_sha256'),(f'firmware_{half}.bin','image_sha256'),(f'firmware_{half}.elf','elf_sha256')]:assert sha(directory/file)==row[key]
    assert 'FLASH_ABORT_COVERED count=1' in (directory/f'{half}.log').read_text()
 result=dict(status='PASS_'+a.ip.upper()+'_SOC',reports=reports,validator_sha256=sha(__file__),
  source_head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
  frequency_tests=26,negative_tests=3,soc_sta_views=15,chip_sta_views=len(IOVIEWS),io_corners=list(IOVIEWS),
  known_limitations=['No routed CTS/SPEF/SDF/OCV signoff'])
 (ROOT/f'build/{a.ip}/soc_acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
 print(a.ip.upper()+'_SOC_ACCEPTANCE_PASS')
if __name__=='__main__':main()
