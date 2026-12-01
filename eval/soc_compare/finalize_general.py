#!/usr/bin/env python3
"""Close measured general-SoC mapping DRC; preserve original RTL and cell logic."""
import importlib.util,json,runpy,sys,copy
from common import *
spec=importlib.util.spec_from_file_location('run',ROOT/'backend/run.py');flow=importlib.util.module_from_spec(spec);spec.loader.exec_module(flow);sys.modules['run']=flow
flow.HERE=HERE/'general';flow.OUT=BUILD/'general';O=flow.OUT/'synth'
old=json.loads((flow.OUT/'inputs.json').read_text())
assert old['sources']==source_hashes('general'),'Stale initial mapping'
snapshot=source_hashes('general')
original=O/'initial_canonical.json'
if not original.exists():original.write_bytes((flow.OUT/'repaired/canonical.json').read_bytes())
d=json.loads(original.read_text());m=d['modules']['minidemo'];cells=m['cells'];before=copy.deepcopy(cells)
upsizes={}
# These four driver pins were the complete union of max-transition violations
# in the two slow corners, using the original 0.75 ns limit and 50 fF outputs.
for name,expected,target in [('_13402_','NOR4X1P4H7R','NOR4X3H7R'),('_13768_','NOR4X0P5H7R','NOR4X2H7R'),('_13770_','NOR4X0P5H7R','NOR4X2H7R'),('_19467_','NOR4X0P5H7R','NOR4X2H7R')]:
 assert cells[name]['type']==expected,(name,cells[name]['type'])
 cells[name]['type']=target;upsizes[name]={'from':expected,'to':target}
for name,c in cells.items():
 check=copy.deepcopy(c);check['type']=before[name]['type'];assert check==before[name],name
# Prove the changed cells using the actual CX55 Liberty Boolean functions.
proof=O/'drive_proof.v';proof.write_text('''module drive_proof(input A,B,C,D,output ok);
wire y0,y1,y2,y3;
NOR4X0P5H7R a(.A(A),.B(B),.C(C),.D(D),.Y(y0));
NOR4X1P4H7R b(.A(A),.B(B),.C(C),.D(D),.Y(y1));
NOR4X2H7R c(.A(A),.B(B),.C(C),.D(D),.Y(y2));
NOR4X3H7R d(.A(A),.B(B),.C(C),.D(D),.Y(y3));
assign ok=(y0==y1)&&(y0==y2)&&(y0==y3);
endmodule
''')
log=flow.yosys([f'read_liberty -ignore_miss_func {TT}',f'read_verilog {proof}','hierarchy -top drive_proof','proc','flatten','opt','sat -verify -prove ok 1'],O,'drive_proof');assert 'SUCCESS' in log
bindings=json.loads((O/'bindings.json').read_text())
for stable,signal in [('u_flash_owner','flash_controller.owner_command'),('u_flash_manual_owner','flash_controller.manual_clock_owner')]:
 matches=[n for n,c in cells.items() if c['type'].startswith('DFF') and c['connections'].get('Q')==m['netnames'][signal]['bits']];assert len(matches)==1
 name=matches[0];cells[stable]=cells.pop(name);bindings[stable]={'signal':signal,'old':name}
(O/'final_bound.json').write_text(json.dumps(d));(O/'bindings.json').write_text(json.dumps(bindings,indent=2)+'\n')
(O/'drive_check.json').write_text(json.dumps({'result':'PASS','original_cells':len(before),'upsizes':upsizes,'connections_identical':True},indent=2)+'\n')
flow.yosys([f'read_json {O}/final_bound.json','check -assert',f'write_verilog -noattr {O}/minidemo.v',f'write_json {O}/minidemo.json',f'tee -o {O}/stats.json stat -json -liberty {TT}'],O,'final_bind')
runpy.run_path(str(ROOT/'backend/repair.py'),run_name='__main__')
runpy.run_path(str(ROOT/'backend/check_repairs.py'),run_name='__main__')
rows=[]
for mode in ['synthesis','sta']:
 for lib in sorted(LIBDIR.glob('*nldm.lib')):
  for period in ([10.] if mode=='synthesis' else [10.,8.,1000/130,1000/132]):
   row=flow.sta_case(flow.OUT/'repaired/minidemo.v',lib,period,mode,flow.OUT/mode);row['mode']=mode;rows.append(row)
(flow.OUT/'timing.json').write_text(json.dumps(rows,indent=2)+'\n')
assert snapshot==source_hashes('general')
old.update({'sources':snapshot,'constraints':{str(p):sha(p) for p in (flow.HERE/'constraints').glob('*.sdc')},'mapped_netlist':sha(flow.OUT/'repaired/minidemo.v')})
old['flow_sources'][str(pathlib.Path(__file__))]=sha(pathlib.Path(__file__))
(flow.OUT/'inputs.json').write_text(json.dumps(old,indent=2)+'\n')
nominal=[r for r in rows if r['period_ns']==10]
assert len(nominal)==14 and all(r['checks']['SETUP']['worst_slack_ns']>=0 and r['checks']['HOLD']['worst_slack_ns']>=.0499 and r['rule_violations']==0 for r in nominal),'100 MHz failed'
print('SOC_STA_PASS general',flush=True)
