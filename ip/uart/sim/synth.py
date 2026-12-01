#!/usr/bin/env python3
"""Identical CX55 flow for original and optimized UART core and wrapper."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import std_lib_dir, tool

import argparse,copy,hashlib,json,os,pathlib,re,subprocess
P=pathlib.Path(__file__).resolve().parents[1]
a=argparse.ArgumentParser();a.add_argument('--variant',choices=['baseline','optimized'],required=True);a.add_argument('--tag');a.add_argument('--periods',default='10,5,4,3,2.5,2');args=a.parse_args()
SRC=P/('baseline/rtl' if args.variant=='baseline' else 'rtl');O=P/'build'/(args.tag or args.variant);O.mkdir(parents=True,exist_ok=True)
D=pathlib.Path(str(std_lib_dir()))
LIB=D/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib';files=[f for f in sorted(SRC.glob('*')) if f.name not in ('uart_defines.v','uart_apb.v')]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
snapshot={str(p):sha(p) for p in sorted(SRC.glob('*'))}
(O/'abc.constr').write_text('set_driving_cell BUFX2H7R\nset_load 15\n')
script=f'read_verilog -sv -I{SRC} '+' '.join(map(str,files))+f'''
hierarchy -check -top uart_ip -chparam EXTERNAL_MODEM 1
synth -flatten -top uart_ip -noabc
check -assert
select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*
write_verilog -noattr {O}/generic.v
dfflibmap -liberty {LIB}
abc -liberty {LIB} -constr {O}/abc.constr -D 1500
clean
read_liberty -lib -ignore_miss_func {LIB}
check -assert
tee -o {O}/stats.json stat -json -liberty {LIB}
write_verilog -noattr {O}/mapped.v
write_json {O}/mapped.json
'''
(O/'synth.ys').write_text(script)
r=subprocess.run([os.environ.get('YOSYS','yosys'),'-s',str(O/'synth.ys')],capture_output=True,text=True,timeout=180)
(O/'yosys.log').write_text(r.stdout+r.stderr);assert r.returncode==0,(r.stdout+r.stderr)[-4000:]
j=json.loads((O/'mapped.json').read_text());m=j['modules']['uart_ip'];cells=m['cells'];original=copy.deepcopy(cells)
fresh=1+max(b for n in m['netnames'].values() for b in n['bits'] if isinstance(b,int));aliases={}
def buf(name,src,dst,typ):
 cells[name]={'hide_name':0,'type':typ,'parameters':{},'attributes':{},'port_directions':{'A':'input','Y':'output'},'connections':{'A':[src],'Y':[dst]}}
# Identical implementation repair on both designs: modest minimum-delay buffers
# on direct modem input paths; output isolation prevents 4 replicated read-data
# lanes from placing 200 fF directly on each internal byte-mux output.
for port_name in ('modem_inputs','in_pwdata'):
 for index,bit in enumerate(m['ports'][port_name]['bits']):
  prev=bit
  for stage in range(3):
   dest=fresh;fresh+=1;buf(f'{port_name}_hold_{index}_{stage}',prev,dest,'BUFX0P5H7R');aliases[dest]=prev;prev=dest
  for name,cell in original.items():
   for port,bits in cell['connections'].items():
    if cell['port_directions'][port]=='input':cells[name]['connections'][port]=[prev if b==bit else b for b in cells[name]['connections'][port]]
# Preserve a real, timed synchronizer stage-to-stage path; only the asynchronous
# port-to-first-stage path is false. Add minimum delay to its short data link.
sync0=m['netnames']['Uregs.i_uart_sync_flops.flop_0']['bits'][0]
sync1=m['netnames']['Uregs.i_uart_sync_flops.sync_dat_o']['bits'][0]
targets=[n for n,c in original.items() if c['connections'].get('Q')==[sync1] and c['connections'].get('D')==[sync0]]
assert len(targets)==1,targets
prev=sync0
for stage in range(3):
 dest=fresh;fresh+=1;buf(f'rx_sync_hold_{stage}',prev,dest,'BUFX0P5H7R');aliases[dest]=prev;prev=dest
cells[targets[0]]['connections']['D']=[prev]
for port_name,port in m['ports'].items():
 if port['direction']!='output':continue
 new=[]
 for index,bit in enumerate(port['bits']):
  dest=fresh;fresh+=1;new.append(dest);buf(f'out_drive_{port_name}_{index}',bit,dest,'BUFX3H7R');aliases[dest]=bit
 port['bits']=new;m['netnames'][port_name]['bits']=new
def resolve(bit):
 while bit in aliases:bit=aliases[bit]
 return bit
for name,old in original.items():
 cur=copy.deepcopy(cells[name]);cur['connections']={pin:[resolve(b) for b in bs] for pin,bs in cur['connections'].items()};assert cur==old,name
(O/'buffered.json').write_text(json.dumps(j))
(O/'buffer_proof.json').write_text(json.dumps({'original_cells':len(original),'identity_buffers':len(aliases),'result':'PASS'},indent=2)+'\n')
r=subprocess.run([os.environ.get('YOSYS','yosys'),'-p',f'read_json {O}/buffered.json; check -assert; tee -o {O}/stats.json stat -json -liberty {LIB}; write_verilog -noattr {O}/mapped.v'],capture_output=True,text=True)
(O/'buffers.log').write_text(r.stdout+r.stderr);assert not r.returncode,(r.stdout+r.stderr)[-3000:]
rows=[]
for lib in sorted(D.glob('ics55_LLSC_H7CR_*_nldm.lib')):
 for period in map(float,args.periods.split(',')):
  name=lib.stem+'_'+str(period);t=O/(name+'.tcl');t.write_text(f'''read_liberty {{{lib}}}
read_verilog {{{O}/mapped.v}}
link_design uart_ip
set PCLK_PERIOD {period}
source {{{P}/constraints/core.sdc}}
report_checks -path_delay max -group_count 1 -digits 4
report_checks -path_delay min -group_count 1 -digits 4
puts "VIOLATIONS"
report_check_types -all_violators
exit
''')
  r=subprocess.run([os.environ.get('OPENSTA',tool('sta', 'OPENSTA')),'-exit',str(t)],capture_output=True,text=True,timeout=60)
  log=r.stdout+r.stderr;(O/(name+'.log')).write_text(log);assert not r.returncode and 'Error:' not in log,log[-3000:]
  sl=re.findall(r'(-?\d+\.\d+)\s+slack \((?:MET|VIOLATED)\)',log);assert len(sl)==2,log
  viol=log.split('VIOLATIONS',1)[1]
  transition=viol.split('max_slew',1)[1] if 'max_slew' in viol else ''
  rows.append({'corner':lib.stem,'period_ns':period,'setup_ns':float(sl[0]),'hold_ns':float(sl[1]),'slew_violations':transition.count('(VIOLATED)')})
  print(args.variant,rows[-1],flush=True)
(O/'timing.json').write_text(json.dumps(rows,indent=2)+'\n')
assert snapshot=={str(p):sha(p) for p in sorted(SRC.glob('*'))}
(O/'inputs.json').write_text(json.dumps({'rtl':snapshot,'netlist':sha(O/'mapped.v'),'script':sha(pathlib.Path(__file__)),'sdc':sha(P/'constraints/core.sdc'),'liberties':{str(p):sha(p) for p in sorted(D.glob('ics55_LLSC_H7CR_*_nldm.lib'))}},indent=2)+'\n')
assert all(r['hold_ns']>=0 and not r['slew_violations'] for r in rows),rows
assert all(r['setup_ns']>=0 for r in rows if r['period_ns']==10),rows
