#!/usr/bin/env python3
"""Reproducible CX55 internal-SoC physical trial; not foundry signoff."""
import argparse,hashlib,json,os,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
from project_env import std_lib,tool
sys.path.insert(0,str(ROOT))
from backend.ics55_main.common import structural_netlist

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('--tag',default='wdg');p.add_argument('--period',type=float,default=10);p.add_argument('--detail',action='store_true');p.add_argument('--density',type=float,default=.35);p.add_argument('--route-iterations',type=int,default=10);p.add_argument('--resume-placed');p.add_argument('--synthesis',type=Path,default=ROOT/'build/rv32_soc/eval');a=p.parse_args()
 assert re.fullmatch(r'[A-Za-z0-9_-]+',a.tag), 'Tag must be a simple directory name'
 assert a.period>0 and .15<=a.density<=.9 and 0<=a.route_iterations<=100
 out=ROOT/'build/physical'/a.tag
 assert not out.exists(), 'Use a new tag to preserve existing physical evidence'
 out.mkdir(parents=True)
 mem=ROOT/'lib/sram/ics55_ecos_sram_512x32_m4_vt2_ports';m=mem.name
 rom=ROOT/'lib/rom/ics55_ecos_rom_1024x32_m8_b1_vt1_ports'
 inputs={'ROM_LEF':rom/(rom.name+'.lef'),'ROM_LIB':rom/(rom.name+'_tt1p2v25cctyp.lib'),
 'TECH_LEF':Path(os.environ['CX55_TECH_LEF']),'STD_LEF':Path(os.environ['CX55_STD_LEF']),
 'SRAM_LEF':mem/(m+'.lef'),'STD_LIB':std_lib(),'SRAM_LIB':mem/(m+'_tt1p2v25cctyp.lib'),
 'SDC':ROOT/'backend/rv32/sta.sdc','CAP_TABLE':Path(os.environ['CX55_CAP_TABLE']),
 'FLOW':ROOT/'backend/physical/flow.tcl','RUNNER':Path(__file__).resolve()}
 inputs['NORMALIZER']=ROOT/'backend/ics55_main/common.py'
 inputs['YOSYS']=Path(tool('yosys')).resolve()
 inputs['SYNTHESIS_MANIFEST']=a.synthesis.resolve()/'manifest.json'
 manifest=json.loads(inputs['SYNTHESIS_MANIFEST'].read_text())
 assert manifest['rom_macro_count']==1 and manifest['macro_count']==32
 for key in ['ROM_LIB','SRAM_LIB','STD_LIB','ROM_LEF']:
  assert sha(inputs[key])==manifest['inputs'][str(inputs[key].resolve())],key
 assert all(sha(ROOT/n)==h for n,h in manifest['sources'].items()),'Resynthesize current SoC first'
 bound=a.synthesis.resolve()/'bound.json';inputs['BOUND_NETLIST']=bound
 assert sha(bound)==manifest['artifacts']['bound.json']
 if a.resume_placed:
  assert re.fullmatch(r'[A-Za-z0-9_-]+',a.resume_placed)
  parent=ROOT/'build/physical'/a.resume_placed;prior=json.loads((parent/'inputs.json').read_text())
  assert prior['soc_sources']==manifest['sources'] and prior['period_ns']==a.period and prior['density']==a.density
  for key in ['TECH_LEF','STD_LEF','SRAM_LEF','ROM_LEF','ROM_LIB','STD_LIB','SRAM_LIB','SDC','CAP_TABLE','BOUND_NETLIST']:
   assert prior['inputs'][str(inputs[key])]==sha(inputs[key]), key
  assert prior['tool_sha256']==sha(tool('openroad'))
  inputs['PLACED_DB']=parent/'placed.odb';inputs['PARENT_INPUTS']=parent/'inputs.json'
  parent_results=json.loads((parent/'results.json').read_text())
  assert parent_results['inputs_sha256']==sha(parent/'inputs.json')
  assert parent_results['artifacts']['placed.odb']==sha(inputs['PLACED_DB'])
 hashes={str(x):sha(x) for x in inputs.values()}
 subprocess.run([tool('yosys'),'-Q','-T','-p',f'read_json {bound}; write_verilog -noattr -simple-lhs {out}/mapped.v'],cwd=ROOT,stdout=(out/'netlist.log').open('w'),stderr=subprocess.STDOUT,check=True)
 structural_netlist(out/'mapped.v',out/'input.v')
 # Interpolate the foundry typical Ctot table at each LEF width/nominal spacing.
 # Ctot folds neighbor coupling into a lumped estimate; no signoff RC extraction.
 text=inputs['CAP_TABLE'].read_text().split('BASIC_CAP_TABLE ...')[1].split('END_BASIC_CAP_TABLE')[0]
 assert 'pulling_resistance_unit : "1kohm"' in inputs['STD_LIB'].read_text()
 tech=inputs['TECH_LEF'].read_text();layers={};lines=[]
 for layer,number in [('MET1',1),('MET2',2),('MET3',3),('MET4',4),('MET5',5),('T4M2',6)]:
  block=re.search(r'^LAYER '+layer+r'\s*\n(.*?)^END '+layer+r'\s*$',tech,re.S|re.M)[1]
  width=float(re.search(r'\bWIDTH\s+([\d.]+)',block)[1]);pitch=float(re.search(r'\bPITCH\s+([\d.]+)',block)[1]);space=pitch-width
  sheet=float(re.search(r'RESISTANCE RPERSQ\s+([\d.]+)',block)[1])
  b=re.search(r'^M'+str(number)+r'\n(.*?)(?=^M\d\n|\Z)',text,re.S|re.M)[1]
  rows=[list(map(float,line.split())) for line in b.splitlines() if re.match(r'^\d',line)]
  def interp(points,x):
   points=sorted(points);assert points[0][0]<=x<=points[-1][0],(layer,x)
   for (x0,y0),(x1,y1) in zip(points,points[1:]):
    if x0<=x<=x1:return y0+(y1-y0)*(x-x0)/(x1-x0)
   return points[-1][1]
  cap=interp([(w,interp([(r[1],r[2]) for r in rows if r[0]==w],space)) for w in sorted({r[0] for r in rows})],width)/1000
  layers[layer]={'width_um':width,'space_um':space,'resistance_ohm_um':sheet/width,'capacitance_pf_um':cap}
  # Liberty uses kohm; set_layer_rc takes STA user units, not ohms.
  lines.append(f'set_layer_rc -layer {layer} -resistance {sheet/width/1000:.10g} -capacitance {cap:.10g}')
 (out/'rc.tcl').write_text('\n'.join(lines)+'\n');(out/'rc.json').write_text(json.dumps(layers,indent=2)+'\n')
 # Remove one unused analog/poly NDR referencing an undefined via rule. No signal
 # routing rule is relaxed; the original PDK file and transformed copy are hashed.
 adapted,n=re.subn(r'NONDEFAULTRULE virtuosoDefaultTaper\n.*?END virtuosoDefaultTaper\n','',tech,flags=re.S)
 assert n==1 and 'USEVIARULE MET1_POLY' not in adapted
 (out/'tech.lef').write_text(adapted)
 values={**inputs,'TECH_LEF':out/'tech.lef','NETLIST':out/'input.v','RC_TCL':out/'rc.tcl','OUT':out,'PERIOD':a.period,'DETAIL':int(a.detail),'DENSITY':a.density,'ROUTE_ITERATIONS':a.route_iterations,'RESUME':int(bool(a.resume_placed))}
 config=out/'config.tcl';config.write_text(''.join(f'set {k} {{{v}}}\n' for k,v in values.items()))
 before=dict(inputs=hashes,soc_sources=manifest['sources'],netlist_sha256=sha(out/'input.v'),rc_sha256=sha(out/'rc.tcl'),adapted_tech_sha256=sha(out/'tech.lef'),period_ns=a.period,density=a.density,route_iterations=a.route_iterations,resume_placed=a.resume_placed,config_sha256=sha(config),
  tool_sha256=sha(tool('openroad')),tool_version=subprocess.check_output([tool('openroad'),'-version'],text=True).strip(),scope='Internal SoC; TT cells/SRAM/ROM; foundry table-interpolated lumped wire RC; no IO ring, PDN, OCV, extracted signoff RC or DRC/LVS')
 (out/'inputs.json').write_text(json.dumps(before,indent=2)+'\n')
 env=dict(os.environ,PHYSICAL_CONFIG=str(config),OMP_NUM_THREADS='8',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1')
 cpu_set=','.join(map(str,sorted(os.sched_getaffinity(0))[:8]))
 result=subprocess.run(['taskset','-c',cpu_set,tool('openroad'),'-exit',str(inputs['FLOW'])],cwd=ROOT,env=env,stdout=(out/'flow.log').open('w'),stderr=subprocess.STDOUT)
 assert hashes=={str(x):sha(x) for x in inputs.values()},'Inputs changed during physical implementation'
 log=(out/'flow.log').read_text();success=result.returncode==0 and 'PHYSICAL_GLOBAL_COMPLETE' in log and (not a.detail or 'PHYSICAL_DETAIL_COMPLETE' in log)
 report=dict(status='COMPLETE' if success else 'FAILED',returncode=result.returncode,inputs_sha256=sha(out/'inputs.json'),log_sha256=sha(out/'flow.log'),
  artifacts={x.name:sha(x) for x in out.iterdir() if x.suffix in ['.odb','.def','.spef','.v','.sdc']})
 (out/'results.json').write_text(json.dumps(report,indent=2)+'\n')
 print('PHYSICAL_'+report['status'],out)
 if not success:print(log[-4000:]);sys.exit(1)
if __name__=='__main__':main()
