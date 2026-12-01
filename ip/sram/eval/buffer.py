"""Distribute macro control loads and add explicit data delay at SRAM inputs."""
import copy


def buffer_macros(original, macro_name):
    design=copy.deepcopy(original)
    mod=design['modules']['cx55_sram']; cells=mod['cells']; nets=mod['netnames']
    nextbit=max(b for n in nets.values() for b in n['bits'] if isinstance(b,int))+1
    buffer_inputs={}; renamed={}; count=0
    stages=7 if 'sram_512x32' in macro_name else 8
    resize_map={'NOR4BBX0P5H7R':'NOR4BBX1H7R'}
    resized=[]
    for name,cell in cells.items():
        if cell['type'] in resize_map:
            resized.append({'cell':name,'from':cell['type'],'to':resize_map[cell['type']]})
            cell['type']=resize_map[cell['type']]

    def allocate(name):
        nonlocal nextbit
        bit=nextbit;nextbit+=1
        nets[name]={'hide_name':0,'bits':[bit],'attributes':{}}
        return bit

    def add(name,src,dst,kind):
        nonlocal count
        cells[name]={'hide_name':0,'type':kind,'parameters':{},'attributes':{},
                     'port_directions':{'A':'input','Y':'output'},
                     'connections':{'A':[src],'Y':[dst]}}
        buffer_inputs[dst]=src;count+=1

    for name,cell in list(cells.items()):
        if cell['type']!=macro_name:continue
        groups={}
        for pin in ['A','D','CEB','GWEB','WEB']:
            for idx,src in enumerate(cell['connections'][pin]):
                if isinstance(src,int):groups.setdefault(src,[]).append((pin,idx))
        for group,(src,loads) in enumerate(groups.items()):
            prev=src
            for stage in range(stages):
                label=f'macro_buffer_{name}_{group}_{stage}'
                nxt=allocate(label+'_net')
                add(label,prev,nxt,'BUFX2H7R' if stage==stages-1 else 'BUFX0P5H7R')
                prev=nxt
            for pin,idx in loads:cell['connections'][pin][idx]=prev

    for name in ['rsp_valid','rsp_error']:
        dst=mod['ports'][name]['bits'][0]
        internal=allocate('internal_'+name);renamed[internal]=dst
        for cell in cells.values():
            for pin,bits in cell['connections'].items():
                cell['connections'][pin]=[internal if b==dst else b for b in bits]
        for net,n in nets.items():
            if net not in mod['ports']:
                n['bits']=[internal if b==dst else b for b in n['bits']]
        prev=internal
        for stage in range(5):
            label=f'output_buffer_{name}_{stage}'
            nxt=dst if stage==4 else allocate(label+'_net')
            add(label,prev,nxt,'BUFX3H7R' if stage==4 else 'BUFX0P5H7R')
            prev=nxt

    # Independently strip added identity cells and compare EVERY original pin
    # connection and top-level port. No changed state or combinational function.
    def source(bit):
        visited=set()
        while bit in buffer_inputs:
            assert bit not in visited,'buffer cycle'
            visited.add(bit);bit=buffer_inputs[bit]
        return renamed.get(bit,bit)
    for name,old in original['modules']['cx55_sram']['cells'].items():
        new=cells[name]
        assert resize_map.get(old['type'],old['type'])==new['type']
        for pin,bits in old['connections'].items():
            assert bits==[source(b) for b in new['connections'][pin]],(name,pin)
    for name,old in original['modules']['cx55_sram']['ports'].items():
        assert old['bits']==[source(b) for b in mod['ports'][name]['bits']],name
    return design,{'added_buffers':count,'original_pin_connections_preserved':True,
                   'macro_input_stages':stages,'response_control_output_stages':5,
                   'resized':resized}
