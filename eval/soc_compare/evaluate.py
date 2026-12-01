#!/usr/bin/env python3
"""Reevaluate whole SoCs using the existing complete SPI/SoC SDC and repair flow."""
import argparse,importlib.util,json,runpy,sys,subprocess
from common import *
a=argparse.ArgumentParser();a.add_argument('variant',choices=VARIANTS);args=a.parse_args();variant=args.variant
spec=importlib.util.spec_from_file_location('run',ROOT/'backend/run.py');flow=importlib.util.module_from_spec(spec);spec.loader.exec_module(flow);sys.modules['run']=flow
flow.HERE=HERE/'general' if variant=='general' else HERE
flow.OUT=BUILD/variant;flow.OUT.mkdir(exist_ok=True)
O=flow.OUT/'synth';O.mkdir(exist_ok=True);snapshot=source_hashes(variant)
(O/'abc.constr').write_text('set_driving_cell BUFX2H7R\nset_load 15\n')
read='read_verilog -sv '+' '.join('-I'+str(p) for p in includes(variant))+' '+' '.join('-D'+d for d in defines(variant))+' '+' '.join(map(str,sources(variant)))
flow.yosys([read,'hierarchy -check -top minidemo','synth -top minidemo -flatten -noabc','check -assert',
 'select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*',f'dfflibmap -liberty {TT}',
 f'abc -liberty {TT} -D 10000 -constr {O}/abc.constr','clean',f'read_liberty -lib -ignore_miss_func {TT}',
 'check -assert',f'write_json {O}/raw.json'],O,'synth')
d=json.loads((O/'raw.json').read_text());m=d['modules']['minidemo'];cells=m['cells'];bindings={}
for stable,signal in {'u_spi_miso_sample':('flash_controller.reader.miso_sample' if variant=='general' else 'flash_controller.miso_sample'),'u_uart_rx_meta':'uart.Uregs.i_uart_sync_flops.flop_0','u_uart_rx_sync':'uart.Uregs.i_uart_sync_flops.sync_dat_o'}.items():
 bits=m['netnames'][signal]['bits'];matches=[n for n,c in cells.items() if c['type'].startswith('DFF') and c['connections'].get('Q')==bits];assert len(matches)==1,(signal,matches)
 old=matches[0];cells[stable]=cells.pop(old);bindings[stable]={'signal':signal,'old':old}
(O/'bound.json').write_text(json.dumps(d));(O/'bindings.json').write_text(json.dumps(bindings,indent=2)+'\n')
flow.yosys([f'read_json {O}/bound.json','check -assert',f'write_verilog -noattr {O}/minidemo.v',f'write_json {O}/minidemo.json',f'tee -o {O}/stats.json stat -json -liberty {TT}'],O,'bind')
if variant=='general':
 # Name cells exactly as in the mapped Verilog before measured drive repair.
 flow.yosys([f'read_liberty -lib -ignore_miss_func {TT}',f'read_verilog {O}/minidemo.v',f'write_json {O}/initial_canonical.json'],O,'initial_canonical')
 record={'sources':snapshot,'flow_sources':{str(p):sha(p) for p in [pathlib.Path(__file__),ROOT/'backend/run.py',ROOT/'backend/repair.py',ROOT/'backend/check_repairs.py']},
  'constraints':{str(p):sha(p) for p in (flow.HERE/'constraints').glob('*.sdc')},'liberties':{str(p):sha(p) for p in LIBDIR.glob('*nldm.lib')},'mapped_netlist':sha(O/'minidemo.v')}
 (flow.OUT/'inputs.json').write_text(json.dumps(record,indent=2)+'\n')
 subprocess.run([sys.executable,HERE/'finalize_general.py'],check=True)
 sys.exit(0)
runpy.run_path(str(ROOT/'backend/repair.py'),run_name='__main__')
runpy.run_path(str(ROOT/'backend/check_repairs.py'),run_name='__main__')
rows=[]
for mode in ('synthesis','sta'):
 for lib in sorted(LIBDIR.glob('*nldm.lib')):
  periods=[10.0] if mode=='synthesis' else [10.0,8.0,1000/130,1000/132]
  for period in periods:
   row=flow.sta_case(flow.OUT/'repaired/minidemo.v',lib,period,mode,flow.OUT/mode);row['mode']=mode;rows.append(row)
(flow.OUT/'timing.json').write_text(json.dumps(rows,indent=2)+'\n')
assert snapshot==source_hashes(variant),'Sources changed during evaluation'
record={'sources':snapshot,'flow_sources':{str(p):sha(p) for p in [pathlib.Path(__file__),ROOT/'backend/run.py',ROOT/'backend/repair.py',ROOT/'backend/check_repairs.py']},
 'constraints':{str(p):sha(p) for p in (flow.HERE/'constraints').glob('*.sdc')},'liberties':{str(p):sha(p) for p in LIBDIR.glob('*nldm.lib')},'mapped_netlist':sha(flow.OUT/'repaired/minidemo.v')}
(flow.OUT/'inputs.json').write_text(json.dumps(record,indent=2)+'\n')
nominal=[r for r in rows if r['period_ns']==10]
assert len(nominal)==14
assert all(r['checks']['SETUP']['worst_slack_ns']>=0 and r['checks']['HOLD']['worst_slack_ns']>=0.0499 and r['rule_violations']==0 for r in nominal),'100 MHz acceptance failed'
print('SOC_STA_PASS',variant,flush=True)
