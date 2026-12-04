"""Identical output isolation and minimum-delay repair, with connection audit."""
import copy,re


def repair(design, module, liberty, hold=None, resize=None):
    result=copy.deepcopy(design);m=result['modules'][module];cells=m['cells']
    for i,name in enumerate(sorted(list(cells))):
        cells[f'g{i:04d}']=cells.pop(name)
    original=copy.deepcopy(m)
    serial=0;nextbit=1+max(b for n in m['netnames'].values() for b in n['bits'] if isinstance(b,int))
    aliases={};lib=liberty.read_text()
    for typ in ('BUFX0P5H7R','BUFX3H7R'):
        block=lib.split('cell ('+typ+')',1)[1].split('\n  cell (',1)[0]
        assert re.findall(r'(?<!\w)function\s*:\s*"([^"]+)"',block)==['A']
    for name,kind in (resize or {}).items():
        def functions(typ):
            block=lib.split('cell ('+typ+')',1)[1].split('\n  cell (',1)[0]
            return re.findall(r'(?<!\w)function\s*:\s*"([^"]+)"',block)
        assert functions(cells[name]['type'])==functions(kind)
        cells[name]['type']=kind
    def buffer(src,kind):
        nonlocal nextbit,serial
        dst=nextbit;nextbit+=1;name=f'timer_buf_{serial:04d}';serial+=1
        cells[name]={'hide_name':0,'type':kind,'parameters':{},'attributes':{},
            'port_directions':{'A':'input','Y':'output'},'connections':{'A':[src],'Y':[dst]}}
        m['netnames'][name+'_net']={'hide_name':0,'attributes':{},'bits':[dst]};aliases[dst]=src
        return dst
    # Drive each unique output with a real library buffer, leaving constants tied.
    outputs={}
    for name,port in m['ports'].items():
        if port['direction']!='output':continue
        for i,bit in enumerate(port['bits']):
            if not isinstance(bit,int):continue
            if bit not in outputs:outputs[bit]=buffer(bit,'BUFX3H7R')
            port['bits'][i]=outputs[bit]
        m['netnames'][name]['bits']=list(port['bits'])
    qbits={c['connections']['Q'][0] for c in original['cells'].values() if c['type'].startswith('DFF')}
    for name,cell in original['cells'].items():
        if not cell['type'].startswith('DFF'):continue
        bit=cell['connections']['D'][0]
        if bit not in qbits:continue
        for _ in range(3):bit=buffer(bit,'BUFX0P5H7R')
        cells[name]['connections']['D']=[bit]
    for name,count in (hold or {}).items():
        assert name in cells and cells[name]['type'].startswith('DFF'),name
        bit=cells[name]['connections']['D'][0]
        for _ in range(count):bit=buffer(bit,'BUFX0P5H7R')
        cells[name]['connections']['D']=[bit]
    def resolve(b):
        while b in aliases:b=aliases[b]
        return b
    for name,cell in original['cells'].items():
        actual=copy.deepcopy(cells[name]);actual['connections']={p:list(map(resolve,b)) for p,b in actual['connections'].items()}
        if name in (resize or {}):actual['type']=cell['type']
        assert actual==cell,name
    for name,port in original['ports'].items():
        assert list(map(resolve,m['ports'][name]['bits']))==port['bits']
    return result,{'result':'PASS','buffers':serial,'original_cells':len(original['cells']),
                   'scope':'Every original pin and top port preserved after stripping proven identity buffers.'}
