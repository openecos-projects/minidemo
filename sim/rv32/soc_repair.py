#!/usr/bin/env python3
"""Pre-layout CX55 data/reset buffering; clocks are reserved for real CTS.

Every inserted buffer is stripped for a pin-by-pin connectivity proof. Resized
cells are checked against actual Liberty Boolean functions. This is a development
netlist experiment, not a replacement for placement-aware setup/hold repair.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
from soc_synth import ROOT, OUT, NAME, TT, MTT, execute


def repair(original, stages=7, fanout=8, resize=None, hold=None):
    design=copy.deepcopy(original)
    mod=design['modules']['rv32_soc'];cells=mod['cells'];nets=mod['netnames']
    # Stable cell names survive write_verilog and make STA endpoints unambiguous.
    renames={n:f'g{k:05d}' for k,n in enumerate(sorted(cells)) if n.startswith('$')}
    for old,new in renames.items():cells[new]=cells.pop(old)
    baseline=copy.deepcopy(mod)
    nextbit=1+max(b for n in nets.values() for b in n['bits'] if isinstance(b,int))
    buffers={};count=0;changed=[];aliases={}
    libtext=TT.read_text()

    def functions(kind):
        block=libtext.split('cell ('+kind+')',1)[1].split('\n  cell (',1)[0]
        return re.findall(r'(?<![\w])function\s*:\s*"([^"]+)"',block)

    def add(src,kind='BUFX2H7R'):
        nonlocal count,nextbit
        name=f'eco_buf_{count:05d}';count+=1
        dst=nextbit;nextbit+=1
        cells[name]={'hide_name':0,'type':kind,'parameters':{},'attributes':{},
                     'port_directions':{'A':'input','Y':'output'},
                     'connections':{'A':[src],'Y':[dst]}}
        nets[name+'_net']={'hide_name':0,'bits':[dst],'attributes':{}}
        buffers[dst]=src
        return dst

    # Isolate package-equivalent loads from internal nets, including SCK. STA
    # propagates the actual SCK buffer delay into the related external clock.
    for port in ['uart_tx','fault','spi_mosi','spi_cs_n','spi_sck','i2c_scl_release','i2c_sda_release','gpio_o','gpio_oe']:
        for index,dst in enumerate(mod['ports'][port]['bits']):
            internal=nextbit;nextbit+=1;aliases[internal]=dst
            suffix=f'_{index}' if len(mod['ports'][port]['bits'])>1 else ''
            nets['internal_'+port+suffix]={'hide_name':0,'bits':[internal],'attributes':{}}
            for cell in cells.values():
                for pin,bits in cell['connections'].items():
                    cell['connections'][pin]=[internal if b==dst else b for b in bits]
            for name,net in nets.items():
                if name not in mod['ports']:net['bits']=[internal if b==dst else b for b in net['bits']]
            add(internal,'BUFX4H7R')
            cells[f'eco_buf_{count-1:05d}']['connections']['Y']=[dst]
            del nets[f'eco_buf_{count-1:05d}_net']

    flop_outputs={c['connections']['Q'][0] for c in cells.values() if c['type'].startswith('DFF')}
    delayed=[]
    for name,cell in list(cells.items()):
        if cell['type'].startswith('DFF') and cell['connections']['D'][0] in flop_outputs:
            prev=cell['connections']['D'][0]
            for _ in range(3):prev=add(prev,'BUFX0P5H7R')
            cell['connections']['D']=[prev];delayed.append(name)
    for name,stages_to_add in (hold or {}).items():
        cell=cells[name]
        assert cell['type'].startswith('DFF') and isinstance(stages_to_add,int) and 0<stages_to_add<=24
        prev=cell['connections']['D'][0]
        for _ in range(stages_to_add):prev=add(prev,'BUFX0P5H7R')
        cell['connections']['D']=[prev]

    for name,cell in list(cells.items()):
        if cell['type']!=NAME:continue
        groups={}
        for pin in ['A','D','CEB','GWEB','WEB']:
            for idx,src in enumerate(cell['connections'][pin]):
                if isinstance(src,int):groups.setdefault(src,[]).append((pin,idx))
        for src,loads in groups.items():
            prev=src
            for stage in range(stages):prev=add(prev,'BUFX2H7R' if stage==stages-1 else 'BUFX0P5H7R')
            for pin,idx in loads:cell['connections'][pin][idx]=prev

    loads={}
    for name,cell in cells.items():
        for pin,bits in cell['connections'].items():
            if cell['port_directions'][pin]!='input':continue
            for idx,bit in enumerate(bits):
                if isinstance(bit,int):loads.setdefault(bit,[]).append((name,pin,idx))
    clocks=set(mod['ports']['clk']['bits'])
    trees=[]
    for bit,sinks in loads.items():
        if bit in clocks or len(sinks)<=fanout:continue
        trees.append({'bit':bit,'loads':len(sinks)})
        # Bottom-up fanout tree. The original driver sees at most fanout buffers.
        while len(sinks)>fanout:
            parents=[]
            for start in range(0,len(sinks),fanout):
                dst=add(bit)
                for name,pin,idx in sinks[start:start+fanout]:cells[name]['connections'][pin][idx]=dst
                parents.append((f'eco_buf_{count-1:05d}','A',0))
            sinks=parents
        # Buffer input rewiring changes the strip map: derive it from final pins.
    buffers={c['connections']['Y'][0]:c['connections']['A'][0] for n,c in cells.items() if n.startswith('eco_buf_')}

    default={'NOR4X0P7H7R':'NOR4X1P4H7R','NOR4BBX0P5H7R':'NOR4BBX1H7R',
             'NOR4X0P5H7R':'NOR4X1P4H7R','NOR4BX0P5H7R':'NOR4BX1H7R'}
    for name,cell in cells.items():
        old=cell['type'];new=(resize or {}).get(name,default.get(old,old))
        if new==old:continue
        assert functions(old) and functions(old)==functions(new),(name,old,new)
        # All library ports must have identical directions and widths.
        assert design['modules'][old]['ports']==design['modules'][new]['ports']
        cell['type']=new;changed.append({'cell':name,'from':old,'to':new})
    for kind in {cells[n]['type'] for n in cells if n.startswith('eco_buf_')}:
        assert functions(kind)==['A'],kind

    def source(bit):
        seen=set()
        while bit in buffers:
            assert bit not in seen,'buffer cycle'
            seen.add(bit);bit=buffers[bit]
        return aliases.get(bit,bit)
    assert mod['ports']==baseline['ports']
    for name,old in baseline['cells'].items():
        new=cells[name]
        assert old['parameters']==new['parameters']
        assert old['port_directions']==new['port_directions']
        assert set(old['connections'])==set(new['connections'])
        for pin,bits in old['connections'].items():
            assert bits==[source(b) for b in new['connections'][pin]],(name,pin)
    return design,{'pin_connections_proven':True,'library_functions_checked':True,
                   'macro_input_stages':stages,'max_data_fanout':fanout,'added_buffers':count,
                   'fanout_trees':trees,'resized':changed,'cell_renames':renames,
                   'direct_flop_hold_buffers':delayed,'output_buffers':list(aliases.values()),
                   'sta_hold_repairs':hold or {}}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--stages',type=int,default=7)
    p.add_argument('--fanout',type=int,default=8)
    p.add_argument('--resize',type=Path)
    p.add_argument('--hold',type=Path)
    args=p.parse_args()
    manifest=json.loads((OUT/'manifest.json').read_text())
    assert all(hashlib.sha256((ROOT/n).read_bytes()).hexdigest()==v for n,v in manifest['sources'].items())
    original=json.loads((OUT/'bound.json').read_text())
    design,audit=repair(original,args.stages,args.fanout,json.loads(args.resize.read_text()) if args.resize else {},
                        json.loads(args.hold.read_text()) if args.hold else {})
    (OUT/'repaired.json').write_text(json.dumps(design))
    (OUT/'repair_audit.json').write_text(json.dumps(audit,indent=2)+'\n')
    (OUT/'repair.ys').write_text('\n'.join([
        f'read_json {OUT/"repaired.json"}','hierarchy -check -top rv32_soc','check -assert',
        f'write_verilog -noattr -simple-lhs {OUT/"soc.v"}',
        f'tee -o {OUT/"repaired_stats.json"} stat -json -liberty {TT} -liberty {MTT}'])+'\n')
    execute(['yosys','-Q','-T','-s',OUT/'repair.ys'],OUT/'repair.log')
    print('SOC_REPAIR_PASS',audit['added_buffers'],'buffers;',len(audit['resized']),'resized')


if __name__=='__main__':main()
