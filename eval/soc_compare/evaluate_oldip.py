#!/usr/bin/env python3
"""Same mapping/hold-repair conditions; old SPI's actual clock and MISO timing."""
import copy,importlib.util,json,runpy,sys
from oldip_common import *
variant='all_oldip'
spec=importlib.util.spec_from_file_location('run',ROOT/'backend/run.py');flow=importlib.util.module_from_spec(spec);spec.loader.exec_module(flow);sys.modules['run']=flow
flow.HERE=HERE/'oldip';flow.OUT=BUILD/variant;flow.OUT.mkdir(exist_ok=True)
O=flow.OUT/'synth';O.mkdir(exist_ok=True);snapshot=source_hashes(variant)
(O/'abc.constr').write_text('set_driving_cell BUFX2H7R\nset_load 15\n')
read='read_verilog -sv '+' '.join('-I'+str(p) for p in includes(variant))+' '+' '.join(map(str,sources(variant)))
flow.yosys([read,'hierarchy -check -top minidemo','synth -top minidemo -flatten -noabc','check -assert',
 'select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*',f'dfflibmap -liberty {TT}',
 f'abc -liberty {TT} -D 10000 -constr {O}/abc.constr','clean',f'read_liberty -lib -ignore_miss_func {TT}',
 'check -assert',f'write_json {O}/raw.json'],O,'synth')
d=json.loads((O/'raw.json').read_text());m=d['modules']['minidemo'];cells=m['cells'];bindings={}
for stable,signal in {'u_uart_rx_meta':'uart.Uregs.i_uart_sync_flops.flop_0','u_uart_rx_sync':'uart.Uregs.i_uart_sync_flops.sync_dat_o'}.items():
 bits=m['netnames'][signal]['bits'];matches=[n for n,c in cells.items() if c['type'].startswith('DFF') and c['connections'].get('Q')==bits];assert len(matches)==1,(signal,matches)
 old=matches[0];cells[stable]=cells.pop(old);bindings[stable]={'signal':signal,'old':old}
(O/'bound.json').write_text(json.dumps(d));(O/'bindings.json').write_text(json.dumps(bindings,indent=2)+'\n')
flow.yosys([f'read_json {O}/bound.json','check -assert',f'write_verilog -noattr {O}/minidemo.v',f'write_json {O}/minidemo.json',f'tee -o {O}/stats.json stat -json -liberty {TT}'],O,'bind')
# Same physical preparation as the other groups: fix measured slew without
# changing logic. These three drivers cover all slow-corner slew violations.
flow.yosys([f'read_liberty -lib -ignore_miss_func {TT}',f'read_verilog {O}/minidemo.v',f'write_json {O}/initial_canonical.json'],O,'canonical')
d=json.loads((O/'initial_canonical.json').read_text());cells=d['modules']['minidemo']['cells'];before=copy.deepcopy(cells)
upgrades=[('_09910_','NOR4BX0P7H7R','NOR4BX2H7R'),('_12523_','NOR4BBX0P5H7R','NOR4BBX2H7R'),('_12549_','NOR4X0P7H7R','NOR4X2H7R')]
proof=['module drive_proof(input A,B,C,D,AN,BN,output ok);'];terms=[]
for i,(name,old,new) in enumerate(upgrades):
 assert cells[name]['type']==old,(name,cells[name]['type']);cells[name]['type']=new
 pins=[p for p,direction in cells[name]['port_directions'].items() if direction=='input']
 args=','.join('.'+p+'('+p+')' for p in pins);proof.append(f'wire y{i}a,y{i}b; {old} a{i}({args},.Y(y{i}a)); {new} b{i}({args},.Y(y{i}b));');terms.append(f'(y{i}a==y{i}b)')
for name,c in cells.items():
 checked=copy.deepcopy(c);checked['type']=before[name]['type'];assert checked==before[name],name
proof+=['assign ok='+'&&'.join(terms)+';','endmodule'];(O/'drive_proof.v').write_text('\n'.join(proof)+'\n')
log=flow.yosys([f'read_liberty -ignore_miss_func {TT}',f'read_verilog {O}/drive_proof.v','hierarchy -top drive_proof','proc','flatten','opt','sat -verify -prove ok 1'],O,'drive_proof');assert 'SUCCESS' in log
(O/'drive_check.json').write_text(json.dumps({'result':'PASS','upgrades':upgrades,'connections_identical':True},indent=2)+'\n')
(O/'driven.json').write_text(json.dumps(d))
flow.yosys([f'read_json {O}/driven.json','check -assert',f'write_verilog -noattr {O}/minidemo.v',f'write_json {O}/minidemo.json',f'tee -o {O}/stats.json stat -json -liberty {TT}'],O,'drive')
runpy.run_path(str(ROOT/'backend/repair.py'),run_name='__main__')
runpy.run_path(str(ROOT/'backend/check_repairs.py'),run_name='__main__')
rows=[]
for mode in ('synthesis','sta'):
 for lib in sorted(LIBDIR.glob('*nldm.lib')):
  for period in ([20.,10.] if mode=='synthesis' else [20.,12.5,10.,8.,1000/130,1000/132]):
   row=flow.sta_case(flow.OUT/'repaired/minidemo.v',lib,period,mode,flow.OUT/mode);row['mode']=mode;rows.append(row)
(flow.OUT/'timing.json').write_text(json.dumps(rows,indent=2)+'\n')
assert snapshot==source_hashes(variant),'Sources changed during evaluation'
record={'sources':snapshot,'flow_sources':{str(p):sha(p) for p in [pathlib.Path(__file__),ROOT/'backend/run.py',ROOT/'backend/repair.py',ROOT/'backend/check_repairs.py']},
 'constraints':{str(p):sha(p) for p in (flow.HERE/'constraints').glob('*.sdc')},'liberties':{str(p):sha(p) for p in LIBDIR.glob('*nldm.lib')},'mapped_netlist':sha(flow.OUT/'repaired/minidemo.v')}
(flow.OUT/'inputs.json').write_text(json.dumps(record,indent=2)+'\n')
for period in [20.,10.]:
 rs=[r for r in rows if r['period_ns']==period]
 print('OLDIP_SYS_MHZ',1000/period,'setup',min(r['checks']['SETUP']['worst_slack_ns'] for r in rs),'hold',min(r['checks']['HOLD']['worst_slack_ns'] for r in rs),'rules',sum(r['rule_violations'] for r in rs),flush=True)
