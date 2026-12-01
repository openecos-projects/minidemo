#!/usr/bin/env python3
"""Multiclock logical equivalence: generic synthesized RTL vs buffered CX55."""
import hashlib,json,os,pathlib,re,subprocess
P=pathlib.Path(__file__).resolve().parents[1];ROOT=P.parents[1];OUT=P/'build/equivalence';OUT.mkdir(exist_ok=True)
rtl=sorted((P/'rtl').glob('*.sv'));net=P/'build/synth/mapped.v'
cells=pathlib.Path(os.environ.get('CX55_CELLS',ROOT/'build/vendor_flash/cx55_functional.v'))
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
snapshot={str(p):digest(p) for p in [*rtl,net,cells]}
(OUT/'prove.ys').write_text('read_verilog -sv '+' '.join(map(str,rtl))+f'''
synth -flatten -top spi_flash_ip -noabc
rename spi_flash_ip gold
read_verilog {cells}
read_verilog {net}
rename spi_flash_ip gate
proc
flatten gold gate
clk2fflogic
opt_clean
equiv_make gold gate equiv
hierarchy -top equiv
equiv_simple
equiv_induct -seq 8
equiv_status -assert
''')
with (OUT/'prove.log').open('w') as f:
    r=subprocess.run([os.environ.get('YOSYS','yosys'),'-Q','-T','-s',str(OUT/'prove.ys')],stdout=f,stderr=subprocess.STDOUT,timeout=300)
log=(OUT/'prove.log').read_text();assert r.returncode==0 and 'Equivalence successfully proven!' in log,log[-3000:]
m=re.search(r'Of those cells (\d+) are proven and 0 are unproven',log);assert m
assert snapshot=={str(p):digest(p) for p in [*rtl,net,cells]}
(OUT/'result.json').write_text(json.dumps({'files':snapshot,'points':int(m[1]),'result':'PASS','scope':'Generic synthesized RTL vs mapped netlist; frontend synthesis and cell functions trusted. Not a proof of all SPI protocol behaviors.'},indent=2)+'\n')
print('EQUIVALENCE_PASS points='+m[1])
