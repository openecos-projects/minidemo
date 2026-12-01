#!/usr/bin/env python3
"""Isolated hold-repair experiments; does not change RTL, SDC or release netlist."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from run import HERE, OUT, LIBDIR, TT, STA, yosys, command, sta_case

BASE=Path(__file__).resolve().parent
p=argparse.ArgumentParser()
p.add_argument('--target-ps',type=float,default=15.0)
a=p.parse_args()
target=a.target_ps/1000
dest=BASE/f'candidate_{a.target_ps:g}ps'
dest.mkdir(exist_ok=True)
# Historical comparison deliberately uses the pre-reset-fix mapped design.
baseline_dir=OUT/'archive_before_reset_fix/repaired'
canonical=json.loads((baseline_dir/'canonical.json').read_text())
base_hash=hashlib.sha256((baseline_dir/'minidemo.v').read_bytes()).hexdigest()

def build(counts):
    d=copy.deepcopy(canonical)
    m=d['modules']['minidemo'];cells=m['cells'];ports=m['ports'];nets=m['netnames']
    bitnum=max(b for n in nets.values() for b in n['bits'] if isinstance(b,int))+1
    def alloc(name):
        nonlocal bitnum
        b=bitnum;bitnum+=1;nets[name]={'hide_name':0,'bits':[b],'attributes':{}};return b
    def buf(name,src,dst,typ):
        cells[name]={'hide_name':0,'type':typ,'parameters':{},'attributes':{},
                    'port_directions':{'A':'input','Y':'output'},'connections':{'A':[src],'Y':[dst]}}
    for pn,p in ports.items():
        if p['direction']!='output':continue
        b=p['bits'][0];internal=alloc('io_drive_'+pn)
        for c in cells.values():
            for pin,bits in c['connections'].items():
                c['connections'][pin]=[internal if x==b else x for x in bits]
        for name,n in nets.items():
            if name not in ports:n['bits']=[internal if x==b else x for x in n['bits']]
        buf('io_buf_'+pn,internal,b,'BUFX3H7R')
    cells['_08266_']['type']='NOR4BX2H7R'
    for name,count in sorted(counts.items()):
        c=cells[name];assert c['type'].startswith('DFF')
        prev=c['connections']['D'][0]
        for j in range(count):
            nxt=alloc(f'hold_{name}_{j}');buf(f'hold_buf_{name}_{j}',prev,nxt,'BUFX0P5H7R');prev=nxt
        c['connections']['D']=[prev]
    (dest/'repaired.json').write_text(json.dumps(d))
    (dest/'canonical.json').write_text(json.dumps(canonical))
    yosys([f'read_json {dest/"repaired.json"}','hierarchy -check -top minidemo','check -assert',
           f'tee -o {dest/"stats.json"} stat -json -liberty {TT} -top minidemo',
           f'write_verilog -noattr {dest/"minidemo.v"}'],dest,'build')
    (dest/'stages.json').write_text(json.dumps(counts,indent=2)+'\n')

counts={};iterations=[]
for iteration in range(8):
    build(counts)
    failures={};worst=10.0
    for corner in ['ff_rcbest_1p32_m40','ff_cbest_1p32_125']:
        for mode in ['sta','synthesis']:
            t=dest/f'probe_{iteration}_{corner}_{mode}.tcl'
            t.write_text(f"""read_liberty {{{LIBDIR / ('ics55_LLSC_H7CR_'+corner+'_nldm.lib')}}}
read_verilog {{{dest / 'minidemo.v'}}}
link_design minidemo
source {{{HERE / 'constraints' / (mode+'.sdc')}}}
report_checks -path_delay min -group_count 4000 -slack_max {target-0.00001:.6f} -digits 6
exit
""")
            log=command([STA,'-exit',t],t.with_suffix('.log'))
            for b in re.split(r'(?=Startpoint:)',log)[1:]:
                ep=re.search(r'Endpoint: (\S+)',b);sl=re.search(r'(-?\d+\.\d+)\s+slack',b)
                if ep and sl:
                    s=float(sl[1]);worst=min(worst,s)
                    if s<target-0.00001:failures[ep[1]]=min(s,failures.get(ep[1],s))
    iterations.append({'iteration':iteration,'hold_buffers':sum(counts.values()),
                       'below_target':len(failures),'worst_in_filtered_report_ns':worst if worst!=10 else None})
    print(dest.name,iterations[-1],flush=True)
    if not failures:break
    for ep in failures:counts[ep]=counts.get(ep,0)+1
else:raise RuntimeError('hold target did not converge')

rows=[]
for mode in ['sta','synthesis']:
    folder=dest/mode;folder.mkdir(exist_ok=True)
    for lib in sorted(LIBDIR.glob('*nldm.lib')):
        rows.append(sta_case(dest/'minidemo.v',lib,10.0,mode,folder))
for r in rows:
    assert r['rule_violations']==0,r
    assert r['checks']['SETUP']['worst_slack_ns']>=0
    assert r['checks']['HOLD']['worst_slack_ns']>=target-0.0001
# Reuse the exact structural and Liberty SAT audit, pointed at this candidate.
check=(HERE/'check_repairs.py').read_text()
check=check.replace("out=OUT/'repaired'",f"out=Path({str(dest)!r})")
exec(compile(check,str(HERE/'check_repairs.py'),'exec'),{'__name__':'__main__'})
assert hashlib.sha256((baseline_dir/'minidemo.v').read_bytes()).hexdigest()==base_hash
summary={'target_ns':target,'hold_buffers':sum(counts.values()),'endpoints':len(counts),
         'iterations':iterations,'corners':rows,'source_release_sha256':base_hash}
(dest/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
print('CANDIDATE VERIFIED',dest,flush=True)
