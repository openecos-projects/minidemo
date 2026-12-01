#!/usr/bin/env python3
"""Prove the technology mapping and repairs against generic synthesized RTL."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'build/flash_acceptance/rtl_gate_equivalence';OUT.mkdir(parents=True,exist_ok=True)
ys=OUT/'prove.ys'
ys.write_text('''read_verilog -sv rtl/spi_fast/spi_flash.v
synth -top spi_flash -noabc
rename spi_flash gold
read_verilog build/vendor_flash/cx55_functional.v
read_verilog eval/yosys/out/fast_read_io/mapped_netlist.v
rename spi_flash gate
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
    r=subprocess.run(['yosys','-Q','-T','-s',str(ys)],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,timeout=300)
log=(OUT/'prove.log').read_text()
assert r.returncode==0 and 'Equivalence successfully proven!' in log
m=re.search(r'Of those cells (\d+) are proven and 0 are unproven',log);assert m
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
(OUT/'summary.json').write_text(json.dumps({'rtl_sha256':digest(ROOT/'rtl/spi_fast/spi_flash.v'),
    'netlist_sha256':digest(ROOT/'eval/yosys/out/fast_read_io/mapped_netlist.v'),
    'proven_points':int(m[1]),'proof_log_sha256':digest(OUT/'prove.log'),
    'scope':'Generic synthesized RTL vs CX55 mapped and buffered netlist, multiclock logic equivalence. Yosys RTL frontend/synthesis and Liberty Boolean functions are trusted; no physical timing or complete SPI protocol proof.'},indent=2)+'\n')
print('PASS mapping/repair equivalence:',m[1],'points')
