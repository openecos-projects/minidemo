#!/usr/bin/env python3
"""CX55 mapping plus conservative PCLK-domain timing (no path exceptions)."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import std_lib_dir, tool

import os,pathlib,subprocess,json,re,hashlib
P=pathlib.Path(__file__).resolve().parents[1];OUT=P/'build/synth';OUT.mkdir(exist_ok=True)
D=pathlib.Path(str(std_lib_dir()))
LIB=pathlib.Path(os.environ.get('CX55_LIB',D/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib'))
(OUT/'abc.constr').write_text('set_driving_cell BUFX2H7R\nset_load 15\n')
ys='\n'.join(['read_verilog -sv '+' '.join(map(str,sorted((P/'rtl').glob('*.sv')))),
 'hierarchy -check -top spi_flash_ip','synth -flatten -top spi_flash_ip -noabc',
 'check -assert','select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*',
 f'dfflibmap -liberty {LIB}',f'abc -liberty {LIB} -constr {OUT}/abc.constr -D 2500','clean',f'read_liberty -lib -ignore_miss_func {LIB}',
 'check -assert',f'tee -o {OUT}/stats.json stat -json -liberty {LIB}',f'write_verilog -noattr {OUT}/mapped.v',f'write_json {OUT}/original.json'])
(OUT/'synth.ys').write_text(ys+'\n')
r=subprocess.run([os.environ.get('YOSYS','yosys'),'-s',str(OUT/'synth.ys')],capture_output=True,text=True);(OUT/'yosys.log').write_text(r.stdout+r.stderr)
assert r.returncode==0,(r.stdout+r.stderr)[-4000:]
# Small, explicit APB write-data hold buffers. Preserve the portable RTL.
j=json.loads((OUT/'original.json').read_text());mod=j['modules']['spi_flash_ip'];cells=mod['cells']
original=json.loads(json.dumps(cells));all_bits=[b for port in mod['ports'].values() for b in port['bits'] if isinstance(b,int)]
all_bits += [b for net in mod['netnames'].values() for b in net['bits'] if isinstance(b,int)]
all_bits += [b for cell in cells.values() for bits in cell['connections'].values() for b in bits if isinstance(b,int)]
fresh=max(all_bits)+1
aliases={}
for index,bit in enumerate(mod['ports']['pwdata']['bits']):
    prev=bit
    for stage in range(3):
        dest=fresh;fresh+=1;name=f'apb_hold_{index}_{stage}'
        cells[name]={'hide_name':0,'type':'BUFX0P5H7R','parameters':{},'attributes':{},'port_directions':{'A':'input','Y':'output'},'connections':{'A':[prev],'Y':[dest]}}
        aliases[dest]=prev;prev=dest
    for name,cell in original.items():
        for port,bits in cell['connections'].items():
            if cell['port_directions'][port]=='input':
                cells[name]['connections'][port]=[prev if b==bit else b for b in cells[name]['connections'][port]]
# Add matching explicit hold cells to the APB address inputs. The later STA run
# identifies the actual limiting bit at each corner; these are isolated input
# trees and do not add delay to internal control or SPI-output paths.
for index,bit in enumerate(mod['ports']['paddr']['bits']):
    prev=bit
    for stage in range(3):
        dest=fresh;fresh+=1;name=f'apb_addr_hold_{index}_{stage}'
        cells[name]={'hide_name':0,'type':'BUFX0P5H7R','parameters':{},'attributes':{},'port_directions':{'A':'input','Y':'output'},'connections':{'A':[prev],'Y':[dest]}}
        aliases[dest]=prev;prev=dest
    for name,cell in original.items():
        for port,bits in cell['connections'].items():
            if cell['port_directions'][port]=='input':
                cells[name]['connections'][port]=[prev if b==bit else b for b in cells[name]['connections'][port]]
# Give direct reset-synchronizer stage links additional minimum delay. These
# paths otherwise have only ~16 ps hold slack at the fastest CX55 corner.
reset_links=0
for pipe in ('reset_pipe','command_reset_pipe'):
    pipe_bits=mod['netnames'][pipe]['bits']
    for name,cell in original.items():
        if cell['connections'].get('Q',[None])[0] not in pipe_bits:
            continue
        src=cell['connections'].get('D',[None])[0]
        if src not in pipe_bits:continue
        prev=src
        for stage in range(3):
            dest=fresh;fresh+=1
            cells[f'reset_hold_{reset_links}_{stage}']={'hide_name':0,'type':'BUFX0P5H7R','parameters':{},'attributes':{},'port_directions':{'A':'input','Y':'output'},'connections':{'A':[prev],'Y':[dest]}}
            aliases[dest]=prev;prev=dest
        cells[name]['connections']['D']=[prev];reset_links+=1
assert reset_links==14,reset_links
# MISO became the shortest remaining input path after synchronizer repair.
miso_bit=mod['ports']['spi_miso']['bits'][0];prev=miso_bit
for stage in range(3):
    dest=fresh;fresh+=1
    cells[f'miso_hold_{stage}']={'hide_name':0,'type':'BUFX0P5H7R','parameters':{},'attributes':{},'port_directions':{'A':'input','Y':'output'},'connections':{'A':[prev],'Y':[dest]}}
    aliases[dest]=prev;prev=dest
for name,cell in original.items():
    for pin,bits in cell['connections'].items():
        if cell['port_directions'][pin]=='input':
            cells[name]['connections'][pin]=[prev if b==miso_bit else b for b in cells[name]['connections'][pin]]
# Size the output buffers for the screening's 50 fF load. This is an
# implementation-only drive-strength
# choice; RTL behavior and the logical equivalence cone remain unchanged.
for port_name,port in mod['ports'].items():
    if port['direction']!='output':
        continue
    for index,bit in enumerate(port['bits']):
        dest=fresh;fresh+=1;name=f'out_drive_{port_name}_{index}'
        drivers=[]
        for cell_name,cell in cells.items():
            for pin,bits in cell['connections'].items():
                if cell['port_directions'][pin]=='output' and bit in bits:
                    drivers.append((cell_name,pin))
        assert len(drivers)==1,(port_name,index,drivers)
        for cell in cells.values():
            for pin,bits in cell['connections'].items():
                if cell['port_directions'][pin] in ('input','output'):
                    cell['connections'][pin]=[dest if b==bit else b for b in bits]
        cells[name]={'hide_name':0,'type':'BUFX3H7R','parameters':{},'attributes':{},
                     'port_directions':{'A':'input','Y':'output'},'connections':{'A':[dest],'Y':[bit]}}
        aliases[dest]=bit
# Exact structural equivalence: resolve added identity buffers and compare every
# original cell input/output bit, parameter and type to the unmodified mapping.
def resolve(b):
    while b in aliases:b=aliases[b]
    return b
for name,old in original.items():
    cur=json.loads(json.dumps(cells[name]));cur['connections']={p:[resolve(b) for b in bs] for p,bs in cur['connections'].items()}
    assert cur==old,name
# Confirm the actual Liberty model describes a pure noninverting buffer.
assert j['modules']['BUFX0P5H7R']['attributes']['blackbox']=='00000000000000000000000000000001'
assert j['modules']['BUFX3H7R']['attributes']['blackbox']=='00000000000000000000000000000001'
libtext=LIB.read_text()
for buffer_type in ('BUFX0P5H7R','BUFX3H7R'):
    match=re.search(r'cell\s*\('+buffer_type+r'\)(.*?)(?=\n\s*cell\s*\(|\Z)',libtext,re.S)
    assert match and re.search(r'function\s*:\s*"A"',match[1])
(OUT/'buffered.json').write_text(json.dumps(j))
(OUT/'hold_proof.json').write_text(json.dumps({'original_cells_compared':len(original),'identity_buffers':len(aliases),'result':'PASS'},indent=2)+'\n')
r=subprocess.run([os.environ.get('YOSYS','yosys'),'-p',f'read_json {OUT}/buffered.json; check -assert; tee -o {OUT}/stats.json stat -json -liberty {LIB}; write_verilog -noattr {OUT}/mapped.v'],capture_output=True,text=True)
(OUT/'buffer.log').write_text(r.stdout+r.stderr);assert r.returncode==0,(r.stdout+r.stderr)[-3000:]
STA=os.environ.get('OPENSTA',tool('sta', 'OPENSTA'))
rows=[]
for lib in sorted(LIB.parent.glob('ics55_LLSC_H7CR_*_nldm.lib')):
    for period in (10,8,6,5,4.63,4,3.95,3.94,3.5,3):
        name=lib.stem+'_'+str(period);tcl=OUT/(name+'.tcl')
        tcl.write_text(f'''read_liberty {{{lib}}}
read_verilog {{{OUT}/mapped.v}}
link_design spi_flash_ip
set PCLK_PERIOD {period}
source {{{P}/constraints/core.sdc}}
puts "CORE_MAX"
report_checks -path_delay max -group_count 1 -digits 4
puts "CORE_MIN"
report_checks -path_delay min -group_count 1 -digits 4
puts "VIOLATIONS"
report_check_types -all_violators
exit
''')
        r=subprocess.run([STA,'-exit',str(tcl)],capture_output=True,text=True);log=r.stdout+r.stderr;(OUT/(name+'.log')).write_text(log)
        assert r.returncode==0 and not re.search(r'Error:',log),log[-2000:]
        slacks=re.findall(r'(-?\d+\.\d+)\s+slack \((?:MET|VIOLATED)\)',log)
        assert len(slacks)==2,log
        violations=log.split('VIOLATIONS',1)[1] if 'VIOLATIONS' in log else ''
        max_transition_violations=len(re.findall(r'\(VIOLATED\)',violations))
        rows.append({'corner':lib.stem,'period_ns':period,'setup_ns':float(slacks[0]),
                     'hold_ns':float(slacks[1]),'max_transition_violations':max_transition_violations})
        print(rows[-1],flush=True)
(OUT/'timing.json').write_text(json.dumps(rows,indent=2)+'\n')
sha=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
(OUT/'inputs.json').write_text(json.dumps({'rtl':{str(p.relative_to(P)):sha(p) for p in sorted((P/'rtl').glob('*.sv'))},'netlist_sha256':sha(OUT/'mapped.v'),'script_sha256':sha(pathlib.Path(__file__)),'sdc_sha256':sha(P/'constraints/core.sdc'),'liberties':{str(p):sha(p) for p in sorted(LIB.parent.glob('ics55_LLSC_H7CR_*_nldm.lib'))}},indent=2)+'\n')
nominal=[row for row in rows if row['period_ns']==10]
assert len(nominal)==7 and all(row['setup_ns']>=0 and row['hold_ns']>=0 and row['max_transition_violations']==0 for row in nominal),nominal
