#!/usr/bin/env python3
"""Measured per-endpoint CX55 hold repair; target 50 ps with unchanged SDC."""
import copy
import json
import re
from run import HERE, OUT, TT, LIBDIR, STA, yosys, command

out=OUT/'repaired';out.mkdir(exist_ok=True)
yosys([f'read_liberty -lib -ignore_miss_func {TT}',f'read_verilog {OUT/"synth/minidemo.v"}',
       f'write_json {out/"canonical.json"}'],out,'canonical')
canonical=json.loads((out/'canonical.json').read_text())
stages={};target=0.050
def build():
    d=copy.deepcopy(canonical);m=d['modules']['minidemo'];cells=m['cells'];nets=m['netnames'];ports=m['ports']
    nextbit=max(b for n in nets.values() for b in n['bits'] if isinstance(b,int))+1
    repairs=[]
    def alloc(name):
        nonlocal nextbit
        b=nextbit;nextbit+=1;nets[name]={'hide_name':0,'bits':[b],'attributes':{}};return b
    def buf(name,src,dst,typ):
        cells[name]={'hide_name':0,'type':typ,'parameters':{},'attributes':{},
                    'port_directions':{'A':'input','Y':'output'},'connections':{'A':[src],'Y':[dst]}}
    for pn,p in ports.items():
        if p['direction']!='output':continue
        assert len(p['bits'])==1
        b=p['bits'][0];internal=alloc('io_drive_'+pn)
        for c in cells.values():
            for pin,bits in c['connections'].items():c['connections'][pin]=[internal if x==b else x for x in bits]
        for n,nv in nets.items():
            if n not in ports:nv['bits']=[internal if x==b else x for x in nv['bits']]
        buf('io_buf_'+pn,internal,b,'BUFX3H7R');repairs.append({'output':pn,'cell':'BUFX3H7R'})
    for name,count in sorted(stages.items()):
        c=cells[name];assert c['type'].startswith('DFF')
        prev=c['connections']['D'][0]
        for j in range(count):
            nxt=alloc(f'hold_{name}_{j}');buf(f'hold_buf_{name}_{j}',prev,nxt,'BUFX0P5H7R');prev=nxt
        c['connections']['D']=[prev];repairs.append({'hold_endpoint':name,'stages':count})
    (out/'repaired.json').write_text(json.dumps(d))
    (out/'repairs.json').write_text(json.dumps(repairs,indent=2)+'\n')
    yosys([f'read_json {out/"repaired.json"}','hierarchy -check -top minidemo','check -assert',
           f'tee -o {out/"stats.json"} stat -json -liberty {TT} -top minidemo',
           f'write_verilog -noattr {out/"minidemo.v"}',f'write_json {out/"minidemo.json"}'],out,'repair')

iterations=[]
for iteration in range(10):
    build();failures=set()
    for corner in ['ff_rcbest_1p32_m40','ff_cbest_1p32_125']:
        for mode in ['sta','synthesis']:
            t=out/f'hold_{iteration}_{corner}_{mode}.tcl'
            t.write_text(f'''read_liberty {{{LIBDIR/('ics55_LLSC_H7CR_'+corner+'_nldm.lib')}}}
read_verilog {{{out/'minidemo.v'}}}
link_design minidemo
source {{{HERE/'constraints'/(mode+'.sdc')}}}
report_checks -path_delay min -group_count 4000 -slack_max {target-0.00001:.6f} -digits 6
exit
''')
            log=command([STA,'-exit',t],t.with_suffix('.log'))
            for block in re.split(r'(?=Startpoint:)',log)[1:]:
                ep=re.search(r'Endpoint: (\S+)',block);s=re.search(r'(-?\d+\.\d+)\s+slack',block)
                if ep and s and float(s[1])<target-0.00001:failures.add(ep[1])
    iterations.append({'iteration':iteration,'hold_buffers':sum(stages.values()),'below_target':len(failures)})
    print(iterations[-1],flush=True)
    if not failures:break
    for ep in failures:stages[ep]=stages.get(ep,0)+1
else:raise RuntimeError('hold repair failed to converge')
(out/'hold_iterations.json').write_text(json.dumps(iterations,indent=2)+'\n')
