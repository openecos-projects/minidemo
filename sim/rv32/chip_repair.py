#!/usr/bin/env python3
"""Electrical clock-load experiment, with identical logical edge polarity.

The equal-depth tree has no placement/wire/skew optimization and is NOT CTS.
Physical implementation must replace it with an actual clock tree.
"""
import copy
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from chip_synth import CHIP
from soc_synth import TT, MTT, execute
from chip_synth import IOTT


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hold')
    args=parser.parse_args()
    hold=json.loads(Path(args.hold).read_text()) if args.hold else {}
    original=json.loads((CHIP/'chip.json').read_text());design=copy.deepcopy(original)
    m=design['modules']['rv32_asic_top'];cells=m['cells'];nets=m['netnames']
    nextbit=1+max(b for n in nets.values() for b in n['bits'] if isinstance(b,int))
    count=0
    renames={}
    for stage,bit in enumerate(nets['reset_sync']['bits']):
        found=[n for n,c in cells.items() if c['type'].startswith('DFF') and c['connections']['Q']==[bit]]
        assert len(found)==1
        old=found[0];new=f'reset_sync_{stage}';cells[new]=cells.pop(old);renames[old]=new
    def add(src,kind):
        nonlocal count,nextbit
        name=f'chip_buf_{count:04d}';count+=1;bit=nextbit;nextbit+=1
        cells[name]={'hide_name':0,'type':kind,'parameters':{},'attributes':{},
            'port_directions':{'A':'input','Y':'output'},'connections':{'A':[src],'Y':[bit]}}
        nets[name+'_net']={'hide_name':0,'bits':[bit],'attributes':{}}
        return bit
    clock=nets['core_clk']['bits'][0]
    sinks=[]
    for name,c in cells.items():
        for pin,bits in c['connections'].items():
            if c['port_directions'][pin]=='input':
                for i,b in enumerate(bits):
                    if b==clock:
                        assert pin in ['CK','CKN','CLK'],(name,pin)
                        sinks.append((name,pin,i))
    depth=math.ceil(math.log(len(sinks),8))
    def branch(src,loads,level):
        output=add(src,'BUFX4H7R')
        if level==1:
            assert len(loads)<=8
            for name,pin,index in loads:cells[name]['connections'][pin][index]=output
        else:
            size=math.ceil(len(loads)/8)
            for i in range(0,len(loads),size):branch(output,loads[i:i+size],level-1)
    branch(clock,sorted(sinks),depth)
    prev=cells['reset_sync_1']['connections']['D'][0]
    for _ in range(4):prev=add(prev,'BUFX0P5H7R')
    cells['reset_sync_1']['connections']['D']=[prev]
    for name,stages in hold.items():
        assert cells[name]['type'].startswith('DFF') and isinstance(stages,int) and 0<stages<=24
        prev=cells[name]['connections']['D'][0]
        for _ in range(stages):prev=add(prev,'BUFX0P5H7R')
        cells[name]['connections']['D']=[prev]
    identities={c['connections']['Y'][0]:c['connections']['A'][0] for n,c in cells.items() if n.startswith('chip_buf_')}
    def source(bit):
        seen=set()
        while bit in identities:
            assert bit not in seen
            seen.add(bit);bit=identities[bit]
        return bit
    baseline=original['modules']['rv32_asic_top']
    assert m['ports']==baseline['ports']
    for n,old in baseline['cells'].items():
        new=cells[renames.get(n,n)]
        assert old['type']==new['type'] and old['parameters']==new['parameters']
        for pin,bits in old['connections'].items():assert bits==[source(b) for b in new['connections'][pin]]
    lib=TT.read_text()
    for kind in ['BUFX4H7R','BUFX0P5H7R']:
        text=lib.split('cell ('+kind+')',1)[1].split('\n  cell (',1)[0]
        assert re.findall(r'(?<![\w])function\s*:\s*"([^"]+)"',text)==['A']
    (CHIP/'buffered.json').write_text(json.dumps(design))
    (CHIP/'repair.ys').write_text('\n'.join([f'read_json {CHIP/"buffered.json"}',
        'hierarchy -check -top rv32_asic_top','check -assert',
        f'write_verilog -noattr -simple-lhs {CHIP/"chip.v"}',
        f'tee -o {CHIP/"buffered_stats.json"} stat -json -liberty {TT} -liberty {MTT} -liberty {IOTT}'])+'\n')
    execute(['yosys','-Q','-T','-s',CHIP/'repair.ys'],CHIP/'repair.log')
    p=CHIP/'manifest.json';manifest=json.loads(p.read_text())
    manifest.update(netlist_sha256=hashlib.sha256((CHIP/'chip.v').read_bytes()).hexdigest(),
        repair={'buffers':count,'clock_sinks':len(sinks),'clock_tree_depth':depth,
                'all_original_pins_proven':True,'buffer_functions_checked':True,'physical_CTS':False,
                'hold_repairs':hold})
    p.write_text(json.dumps(manifest,indent=2)+'\n')
    print('CHIP_ELECTRICAL_TREE_PASS',{**manifest['repair'],'hold_repairs':len(hold)},flush=True)


if __name__=='__main__':main()
