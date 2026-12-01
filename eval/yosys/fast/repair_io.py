#!/usr/bin/env python3
"""Explicit CX55 pre-layout IO buffering; never changes timing exceptions.

Synthesis treats output-flop pins as endpoints and cannot upsize their load
trees in ABC. Isolate those Q pins with real buffers and add short APB input
hold chains. The result must pass the independent gate-netlist regression.
"""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import tool

import argparse
import json
from pathlib import Path
import subprocess
import shutil
import re
from run import DEFAULT_LIBERTY

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--source',type=Path,default=Path('eval/yosys/out/fast_read_final'))
p.add_argument('--out-dir',type=Path,default=Path('eval/yosys/out/fast_read_io'))
p.add_argument('--liberty',type=Path,default=DEFAULT_LIBERTY)
p.add_argument('--input-hold-stages',type=int,default=3)
a=p.parse_args(); a.source=a.source.resolve(); a.out_dir=a.out_dir.resolve()
a.out_dir.mkdir(parents=True,exist_ok=True)
def yosys(commands,tag):
    script=a.out_dir/(tag+'.ys'); script.write_text('\n'.join(commands)+'\n')
    r=subprocess.run(['yosys','-Q','-T','-s',str(script)],capture_output=True,text=True)
    (a.out_dir/(tag+'.log')).write_text(r.stdout+r.stderr)
    if r.returncode: raise RuntimeError(r.stdout[-3000:]+r.stderr)
yosys([f'read_liberty -lib -ignore_miss_func {a.liberty}',
       f'read_verilog {a.source / "mapped_netlist.v"}',
       f'write_json {a.out_dir / "canonical.json"}'],'canonical')
d=json.loads((a.out_dir/'canonical.json').read_text()); m=d['modules']['spi_flash']
cells=m['cells']; ports=m['ports']; nets=m['netnames']
nextbit=max(b for n in nets.values() for b in n['bits'] if isinstance(b,int))+1
repairs=[]
def alloc(name):
    global nextbit
    b=nextbit; nextbit+=1
    nets[name]={'hide_name':0,'bits':[b],'attributes':{}}
    return b
def buffer(name,src,dst,kind):
    cells[name]={'hide_name':0,'type':kind,'parameters':{},'attributes':{},
                 'port_directions':{'A':'input','Y':'output'},
                 'connections':{'A':[src],'Y':[dst]}}
for pname,port in ports.items():
    if port['direction']!='output': continue
    for i,b in enumerate(port['bits']):
        if not isinstance(b,int): continue
        internal=alloc(f'io_drive_{pname}_{i}')
        for c in cells.values():
            for pin,bits in c['connections'].items():
                c['connections'][pin]=[internal if x==b else x for x in bits]
        for name,n in nets.items():
            if name not in ports:
                n['bits']=[internal if x==b else x for x in n['bits']]
        buffer(f'io_buf_{pname}_{i}',internal,b,'BUFX3H7R')
        repairs.append({'output':pname,'bit':i,'cell':'BUFX3H7R'})
for pname in ['paddr','psel','penable','pwrite','pwdata','pwstrb']:
    for i,b in enumerate(ports[pname]['bits']):
        sinks=[(c,pin) for c in cells.values() for pin,bits in c['connections'].items()
               if b in bits and c['port_directions'][pin]=='input']
        if not sinks: continue
        prev=b
        for stage in range(a.input_hold_stages):
            nxt=alloc(f'apb_delay_{pname}_{i}_{stage}')
            buffer(f'apb_hold_{pname}_{i}_{stage}',prev,nxt,'BUFX0P5H7R')
            prev=nxt
        for c,pin in sinks:
            c['connections'][pin]=[prev if x==b else x for x in c['connections'][pin]]
        repairs.append({'input':pname,'bit':i,'stages':a.input_hold_stages})
# Reset-release shift register has direct Q->D links. Measured fast-corner
# deficit is 34 ps with 100 ps uncertainty. Three minimum buffers restore
# positive hold without changing the reset sequence or timing exceptions.
reset_bits=nets['reset_pipe']['bits']
for i,bit in enumerate(reset_bits[1:],1):
    matches=[(n,c) for n,c in cells.items() if c['type'].startswith('DFF') and c['connections'].get('Q')==[bit]]
    assert len(matches)==1,(i,matches)
    name,c=matches[0];prev=c['connections']['D'][0]
    for j in range(3):
        nxt=alloc(f'reset_hold_{i}_{j}')
        buffer(f'reset_hold_buf_{i}_{j}',prev,nxt,'BUFX0P5H7R');prev=nxt
    c['connections']['D']=[prev]
    repairs.append({'reset_endpoint':name,'bit':i,'stages':3})
(a.out_dir/'repaired.json').write_text(json.dumps(d))
yosys([f'read_json {a.out_dir / "repaired.json"}', 'hierarchy -check -top spi_flash',
       'check -assert',
       f'tee -o {a.out_dir / "mapped_stats.json"} stat -json -liberty {a.liberty} -top spi_flash',
       f'write_verilog -noattr {a.out_dir / "mapped_netlist.v"}',
       f'write_json {a.out_dir / "mapped_netlist.json"}'],'repair')
(a.out_dir/'repairs.json').write_text(json.dumps(repairs,indent=2)+'\n')
for name in ['manifest.json','source_spi_flash.v']:
    if (a.source/name).exists(): shutil.copy2(a.source/name,a.out_dir/name)
# Catch remaining short feedback paths after re-mapping. Do not assume that
# cell instance names or the worst endpoint survive an RTL revision.
sta=tool('sta', 'OPENSTA')
for iteration in range(8):
    failures=set()
    for corner in ['ff_rcbest_1p32_m40','ff_cbest_1p32_125']:
        script=a.out_dir/f'hold_probe_{iteration}_{corner}.tcl'
        lib=a.liberty.with_name('ics55_LLSC_H7CR_'+corner+'_nldm.lib')
        script.write_text(f'''read_liberty {{{lib}}}
read_verilog {{{a.out_dir/'mapped_netlist.v'}}}
link_design spi_flash
create_clock -name PCLK -period 4.63 [get_ports pclk]
set_clock_transition 0.1 [all_clocks]
set_clock_uncertainty 0.1 [all_clocks]
set_propagated_clock [all_clocks]
set_load 0.05 [all_outputs]
report_checks -from [all_registers -cells] -to [all_registers -cells] -path_delay min -group_count 1000 -slack_max 0.01499 -digits 6
exit
''')
        r=subprocess.run([sta,'-exit',str(script)],capture_output=True,text=True)
        script.with_suffix('.log').write_text(r.stdout+r.stderr)
        assert r.returncode==0 and 'Error:' not in r.stdout
        for block in re.split(r'(?=Startpoint:)',r.stdout)[1:]:
            ep=re.search(r'Endpoint: (\S+)',block);sl=re.search(r'(-?\d+\.\d+)\s+slack',block)
            if ep and sl and float(sl[1])<0.01499:failures.add(ep[1])
    if not failures:break
    for name in sorted(failures):
        c=cells[name];assert c['type'].startswith('DFF')
        prev=c['connections']['D'][0];nxt=alloc(f'reg_hold_{name}_{iteration}')
        buffer(f'reg_hold_buf_{name}_{iteration}',prev,nxt,'BUFX0P5H7R')
        c['connections']['D']=[nxt]
        repairs.append({'internal_hold_endpoint':name,'iteration':iteration,'stages':1})
    (a.out_dir/'repaired.json').write_text(json.dumps(d))
    yosys([f'read_json {a.out_dir/"repaired.json"}','hierarchy -check -top spi_flash','check -assert',
           f'tee -o {a.out_dir/"mapped_stats.json"} stat -json -liberty {a.liberty} -top spi_flash',
           f'write_verilog -noattr {a.out_dir/"mapped_netlist.v"}',
           f'write_json {a.out_dir/"mapped_netlist.json"}'],'repair')
else:raise RuntimeError('SPI internal hold repair did not converge')
(a.out_dir/'repairs.json').write_text(json.dumps(repairs,indent=2)+'\n')
print('Buffered',len(repairs),'IO bits:',a.out_dir)
