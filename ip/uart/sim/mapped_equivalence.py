#!/usr/bin/env python3
"""Check final CX55 buffered netlist against the optimized generic design."""
import hashlib,json,pathlib,re,subprocess
P=pathlib.Path(__file__).resolve().parents[1];ROOT=P.parents[1];O=P/'build/mapped_equivalence';O.mkdir(exist_ok=True)
src=[p for p in sorted((P/'rtl').glob('*')) if p.name not in ('uart_defines.v','uart_apb.v')]
net=P/'build/optimized/mapped.v';cells=ROOT/'build/vendor_flash/cx55_functional.v'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();files=[*src,P/'rtl/uart_defines.v',net,cells,pathlib.Path(__file__)]
snapshot={str(p):sha(p) for p in files}
script=f'read_verilog -sv -I{P}/rtl '+' '.join(map(str,src))+f'''
hierarchy -check -top uart_ip -chparam EXTERNAL_MODEM 1
synth -flatten -top uart_ip -noabc
rename uart_ip gold
read_verilog {cells}
read_verilog {net}
rename uart_ip gate
proc
flatten gold gate
clk2fflogic
opt_clean
equiv_make gold gate equiv
hierarchy -top equiv
equiv_simple
equiv_induct -seq 8
equiv_status -assert
'''
(O/'prove.ys').write_text(script)
with (O/'prove.log').open('w') as f:r=subprocess.run(['yosys','-Q','-T','-s',str(O/'prove.ys')],stdout=f,stderr=subprocess.STDOUT,timeout=300)
log=(O/'prove.log').read_text();assert not r.returncode and 'Equivalence successfully proven!' in log,log[-4000:]
m=re.search(r'Of those cells (\d+) are proven and 0 are unproven',log);assert m
assert snapshot=={str(p):sha(p) for p in files}
(O/'result.json').write_text(json.dumps({'files':snapshot,'result':'PASS','points':int(m[1]),'scope':'Optimized generic synthesis vs final buffered CX55 mapping; frontend/cell functions trusted.'},indent=2)+'\n')
print('MAPPED_EQUIVALENCE_PASS points='+m[1])
