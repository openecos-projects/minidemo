#!/usr/bin/env python3
"""Source-bound detailed routing, retaining failures; no parasitic extraction."""
import argparse,json,os,re,shutil,subprocess,sys
from pathlib import Path
from audit import ROOT,sha
sys.path.insert(0,str(ROOT/'tools'))
from project_env import tool

def main():
 p=argparse.ArgumentParser();p.add_argument('--parent',default='wdg_closed');p.add_argument('--tag',required=True);p.add_argument('--iterations',type=int,default=40);a=p.parse_args()
 assert all(re.fullmatch(r'[A-Za-z0-9_-]+',x) for x in [a.parent,a.tag])
 assert 1<=a.iterations<=64
 parent=ROOT/'build/physical'/a.parent;out=ROOT/'build/physical'/a.tag
 subprocess.run([sys.executable,ROOT/'backend/physical/audit.py','--tag',a.parent],check=True,stdout=subprocess.DEVNULL)
 assert not out.exists();out.mkdir(parents=True)
 prior=json.loads((parent/'inputs.json').read_text())
 inputs=[Path(__file__).resolve(),ROOT/'backend/physical/detail_strict.tcl',parent/'inputs.json',parent/'results.json',parent/'global.odb',parent/'global.v',parent/'config.tcl']
 hashes={str(p):sha(p) for p in inputs}
 shutil.copy2(ROOT/'backend/physical/detail_strict.tcl',out/'executed_flow.tcl')
 shutil.copy2(Path(__file__).resolve(),out/'executed_runner.py')
 config=out/'config.tcl';config.write_text(f'source {{{parent}/config.tcl}}\nset PARENT {{{parent}}}\nset OUT {{{out}}}\nset ITERATIONS {a.iterations}\n')
 record=dict(inputs=hashes,parent_inputs=prior,tool_sha256=sha(tool('openroad')),config_sha256=sha(config),iterations=a.iterations)
 (out/'inputs.json').write_text(json.dumps(record,indent=2)+'\n')
 available=sorted(os.sched_getaffinity(0));selected=(available[64:96] if len(available)>=96 else available[:32])
 cpus=','.join(map(str,selected))
 env=dict(os.environ,DETAIL_CONFIG=str(config),OMP_NUM_THREADS='32',OPENBLAS_NUM_THREADS='1')
 r=subprocess.run(['taskset','-c',cpus,tool('openroad'),'-threads','32','-exit',str(ROOT/'backend/physical/detail_strict.tcl')],env=env,cwd=ROOT,stdout=(out/'flow.log').open('w'),stderr=subprocess.STDOUT)
 assert hashes=={str(p):sha(p) for p in inputs}
 log=(out/'flow.log').read_text();done=r.returncode==0 and 'DETAIL_COMPLETE' in log and not re.search(r'\bERROR\b|Error:',log)
 drc=out/'drc.rpt';count=drc.read_text().count('violation type:') if drc.exists() else None
 result=dict(status='DRC_CLEAN' if done and count==0 else 'NOT_CLOSED',completed=done,returncode=r.returncode,drc_count=count,inputs_sha256=sha(out/'inputs.json'),log_sha256=sha(out/'flow.log'),artifacts={p.name:sha(p) for p in out.iterdir() if p.suffix in ['.odb','.def','.v','.rpt','.spef','.tcl','.py']},scope='Internal SoC signal detailed-route DRC under LEF rules; no foundry DRC/LVS or PG signoff, no extraction')
 (out/'results.json').write_text(json.dumps(result,indent=2)+'\n');print(result['status'],count)
 if result['status']!='DRC_CLEAN':raise SystemExit(1)
if __name__=='__main__':main()
