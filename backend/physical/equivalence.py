#!/usr/bin/env python3
"""Compositional Boolean/sequential connectivity proof against synthesis mapping.

All original cell outputs are cutpoints, memory-macro ports are matched exactly, and
only proven unary Boolean cells/ties may be removed. This is zero-delay logic
and sequential-control equivalence, not physical timing verification.
"""
import argparse,copy,itertools,json,subprocess,sys
from pathlib import Path
from audit import ROOT,sha
sys.path.insert(0,str(ROOT/'tools'))
from project_env import std_lib,tool

def inv(x):
 if x==0:return 1
 if x==1:return 0
 if isinstance(x,tuple) and x[0]=='not':return x[1]
 return ('not',x)
def op(kind,a,b):
 if a==b:return a
 if kind=='and':
  if a==0 or b==0:return 0
  if a==1:return b
  if b==1:return a
 else:
  if a==1 or b==1:return 1
  if a==0:return b
  if b==0:return a
 return (kind,*sorted([a,b],key=repr))

def same(a,b):
 if a==b:return True
 def leaves(e):
  if not isinstance(e,tuple):return set() if isinstance(e,int) else {e}
  return set().union(*(leaves(x) for x in e[1:]))
 if (isinstance(a,tuple) and a[0].startswith('$_')) or (isinstance(b,tuple) and b[0].startswith('$_')):
  return isinstance(a,tuple) and isinstance(b,tuple) and a[0]==b[0] and len(a)==len(b) and all(x[0]==y[0] and same(x[1],y[1]) for x,y in zip(a[1:],b[1:]))
 names=sorted(leaves(a)|leaves(b));assert len(names)<=16, len(names)
 def ev(e,values):
  if isinstance(e,int):return e
  if isinstance(e,str):return values[e]
  if e[0]=='not':return 1-ev(e[1],values)
  x,y=ev(e[1],values),ev(e[2],values)
  return x&y if e[0]=='and' else x|y
 return all(ev(a,dict(zip(names,bits)))==ev(b,dict(zip(names,bits))) for bits in itertools.product([0,1],repeat=len(names)))

def prove(gold,gate,lib,stubs):
 def ports(c):return (stubs[c['type']] if c['type'] in stubs else lib[c['type']])['ports']
 def model(c,signals):
  m=lib[c['type']];values={'0':0,'1':1};drivers={};states=[]
  for p,d in m['ports'].items():
   if d['direction']=='input':
    assert len(d['bits'])==1
    values[d['bits'][0]]=signals[p]
  for cell in m['cells'].values():
   for pin,d in cell['port_directions'].items():
    if d=='output':
     for bit in cell['connections'][pin]:drivers[bit]=(cell,pin)
  def val(bit):
   if bit in values:return values[bit]
   cell,pin=drivers[bit];kind=cell['type'];co=cell['connections']
   if kind=='$_NOT_':r=inv(val(co['A'][0]))
   elif kind in ['$_AND_','$_OR_']:r=op('and' if kind=='$_AND_' else 'or',val(co['A'][0]),val(co['B'][0]))
   elif kind.startswith(('$_DFF','$_DLATCH')):
    # Enabled flops express D as E?D:Q in Liberty. Treat the previous Q as
    # a symbolic state while comparing the complete next-state function.
    values[bit]='STATE:'+str(len(states));states.append(bit)
    r=(kind,*[(p,val(co[p][0])) for p,d in sorted(cell['port_directions'].items()) if d=='input'])
   else:raise AssertionError(('unsupported primitive',kind))
   values[bit]=r;return r
  return {p:val(d['bits'][0]) for p,d in m['ports'].items() if d['direction']=='output'}
 def transparent(c):
  if c['type'] in stubs:return None
  ps=ports(c);ins=[p for p,d in ps.items() if d['direction']=='input'];outs=[p for p,d in ps.items() if d['direction']=='output']
  if len(ins)>1 or len(outs)!=1:return None
  expr=model(c,{p:p for p in ins})[outs[0]]
  if expr in [0,1]:return outs[0],expr,None
  if ins and expr in [ins[0],inv(ins[0])]:return outs[0],0 if expr==ins[0] else 1,ins[0]
  return None
 def network(m):
  drivers={};cache={'0':0,'1':1};unary={}
  for p,d in m['ports'].items():
   if d['direction']=='input':
    for i,b in enumerate(d['bits']):cache[b]=f'PORT:{p}:{i}'
  for n,c in m['cells'].items():
   t=transparent(c)
   if t:unary[n]=t
   for p,d in ports(c).items():
    if d['direction']=='output':
     for i,b in enumerate(c['connections'].get(p,[])):
      if isinstance(b,int):
       assert b not in drivers and b not in cache,('multiple drivers',n,p)
       drivers[b]=(n,p,i)
  visiting=set()
  def source(b):
   if b in cache:return cache[b]
   assert b not in visiting,'unary cycle';visiting.add(b)
   assert b in drivers,('undriven net',b)
   n,p,i=drivers[b];c=m['cells'][n]
   if n in unary:
    out,pol,inp=unary[n];r=pol if inp is None else source(c['connections'][inp][0]);r=inv(r) if inp is not None and pol else r
   else:r=f'CELL:{n}:{p}:{i}'
   visiting.remove(b);cache[b]=r;return r
  return source,unary
 gs,gu=network(gold);ss,su=network(gate)
 assert set(gold['cells'])<=set(gate['cells'])
 for n in set(gate['cells'])-set(gold['cells']):assert n in su,('extra logic',n)
 checked=0
 for n,c in gold['cells'].items():
  d=gate['cells'][n]
  if n in gu:
   assert n in su
   continue
  assert ports(c).keys()==ports(d).keys(),n
  if c['type'] in stubs:
   assert d['type']==c['type']
   for p in ports(c):
    assert [gs(b) for b in c['connections'][p]]==[ss(b) for b in d['connections'][p]],(c['type'],n,p)
  else:
   a=model(c,{p:gs(c['connections'][p][0]) for p,k in ports(c).items() if k['direction']=='input'})
   b=model(d,{p:ss(d['connections'][p][0]) for p,k in ports(d).items() if k['direction']=='input'})
   for p in a:assert same(a[p],b[p]),(n,p,c['type'],d['type'],a[p],b[p])
  checked+=1
 assert gold['ports'].keys()==gate['ports'].keys()
 for p,d in gold['ports'].items():
  e=gate['ports'][p];assert d['direction']==e['direction'] and len(d['bits'])==len(e['bits'])
  if d['direction']=='output':assert [gs(b) for b in d['bits']]==[ss(b) for b in e['bits']],p
 return dict(cutpoint_cells=checked,original_cells=len(gold['cells']),physical_cells=len(gate['cells']),extra_unary_cells=len(set(gate['cells'])-set(gold['cells'])))

def main():
 p=argparse.ArgumentParser();p.add_argument('--gold',type=Path,required=True);p.add_argument('--netlist',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
 p.add_argument('--tie-high',default='TIEHIH7R');p.add_argument('--tie-low',default='TIELOH7R')
 a=p.parse_args();a.out.mkdir(parents=True,exist_ok=True)
 gold=a.gold;stubs=[ROOT/'lib/sram/ics55_ecos_sram_512x32_m4_vt2_ports/ics55_ecos_sram_512x32_m4_vt2_ports_stub.v',ROOT/'lib/rom/ics55_ecos_rom_1024x32_m8_b1_vt1_ports/ics55_ecos_rom_1024x32_m8_b1_vt1_ports_stub.v']
 inputs=[Path(__file__).resolve(),gold,a.netlist,*stubs,std_lib(),Path(tool('yosys'))];hashes={str(p.resolve()):sha(p) for p in inputs}
 def yosys(script,name):
  with (a.out/(name+'.log')).open('w') as log:subprocess.run([tool('yosys'),'-Q','-T','-p',script],stdout=log,stderr=subprocess.STDOUT,check=True)
  return json.loads((a.out/(name+'.json')).read_text())['modules']
 lib=yosys(f'read_liberty -ignore_miss_func {std_lib()}; proc; write_json {a.out}/library.json','library')
 st=yosys('read_verilog -lib '+' '.join(map(str,stubs))+f'; write_json {a.out}/stub.json','stub')
 stubs_by_name={name:module for name,module in st.items()}
 g=yosys(f'read_verilog {gold}; write_json {a.out}/gold.json','gold')['rv32_soc'];h=yosys(f'read_verilog {a.netlist}; write_json {a.out}/gate.json','gate')['rv32_soc']
 result=prove(g,h,lib,stubs_by_name)
 negatives=[]
 faults=['ff_data','ff_clock','sram_config','rom_address','tie_polarity','top_output']
 if any(c['type'].startswith('EDFF') for c in h['cells'].values()):faults.append('ff_enable')
 for fault in faults:
  bad=copy.deepcopy(h)
  if fault=='ff_enable':
   enabled=next(n for n,c in g['cells'].items() if c['type'].startswith('EDFF') and isinstance(c['connections']['E'][0],int))
   bad['cells'][enabled]['connections']['E']=['0']
  elif fault.startswith('ff_'):
   target=next(c for c in bad['cells'].values() if c['type'].startswith('DFF') and c['connections']['D'][0] not in ['0','1'])
   clock=next(p for p in ['CK','CKN'] if p in target['connections'])
   target['connections']['D' if fault=='ff_data' else clock]=['0']
  elif fault=='sram_config':
   target=next(c for c in bad['cells'].values() if c['type']=='ics55_ecos_sram_512x32_m4_vt2_ports')
   target['connections']['MAR'][3]='0'
  elif fault=='rom_address':
   target=next(c for c in bad['cells'].values() if c['type']=='ics55_ecos_rom_1024x32_m8_b1_vt1_ports')
   target['connections']['A'][0]='0'
  elif fault=='tie_polarity':
   target=next(c for c in bad['cells'].values() if c['type']==a.tie_high)
   target['type']=a.tie_low
  else:bad['ports']['spi_sck']['bits']=['0']
  try:prove(g,bad,lib,stubs_by_name)
  except AssertionError:negatives.append(fault)
  else:raise AssertionError(('negative control not detected',fault))
 assert hashes=={str(p.resolve()):sha(p) for p in inputs}
 result.update(status='PASS_COMPOSITIONAL_EQUIVALENCE',inputs=hashes,negative_controls_detected=negatives,scope='Zero-delay cell function/control and all interconnect cutpoints; SRAM and generated ROM contents assumed identical, all macro ports checked; not SDF/timing equivalence')
 (a.out/'results.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':main()
