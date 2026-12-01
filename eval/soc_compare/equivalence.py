#!/usr/bin/env python3
"""Prove generic synthesis versus the complete repaired CX55 SoC netlist."""
import argparse,json,re,subprocess
from common import *
a=argparse.ArgumentParser();a.add_argument('variant',choices=VARIANTS);v=a.parse_args().variant
O=BUILD/v/'equivalence';O.mkdir(exist_ok=True)
cells=ROOT/'build/vendor_flash/cx55_functional.v';net=BUILD/v/'repaired/minidemo.v'
files={**source_hashes(v),str(cells):sha(cells),str(net):sha(net),str(pathlib.Path(__file__)):sha(pathlib.Path(__file__))}
read='read_verilog -sv '+' '.join('-I'+str(p) for p in includes(v))+' '+' '.join('-D'+d for d in defines(v))+' '+' '.join(map(str,sources(v)))
script=read+f'''
hierarchy -check -top minidemo
synth -flatten -top minidemo -noabc
rename minidemo gold
read_verilog {cells}
read_verilog {net}
rename minidemo gate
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
with (O/'prove.log').open('w') as f:r=subprocess.run(['yosys','-Q','-T','-s',str(O/'prove.ys')],stdout=f,stderr=subprocess.STDOUT,timeout=600)
log=(O/'prove.log').read_text();assert r.returncode==0 and 'Equivalence successfully proven!' in log,log[-3000:]
m=re.search(r'Of those cells (\d+) are proven and 0 are unproven',log);assert m
for p,digest in files.items():assert sha(p)==digest,('Changed input',p)
(O/'result.json').write_text(json.dumps({'result':'PASS','points':int(m[1]),'files':files,'scope':'Generic synthesis versus repaired mapped netlist; Yosys frontend and CX55 functional models trusted; no physical timing proof.'},indent=2)+'\n')
print('SOC_EQUIVALENCE_PASS',v,m[1],flush=True)
