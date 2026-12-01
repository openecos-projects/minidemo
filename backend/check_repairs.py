#!/usr/bin/env python3
"""Prove the local Boolean cell replacements, then verify every connection.

This is an exact structural check of these particular netlist repairs. It is
not an RTL-to-gates equivalence proof or a metastability/physical timing proof.
"""
import hashlib
import json
from pathlib import Path
from run import OUT, TT, yosys

out=OUT/'repaired'
gold=json.loads((out/'canonical.json').read_text())['modules']['minidemo']
gate=json.loads((out/'repaired.json').read_text())['modules']['minidemo']
gc=gold['cells'];nc=gate['cells']
extra=set(nc)-set(gc)
upsized=[]
aliases={}
for name in extra:
    c=nc[name]
    assert c['type'] in ('BUFX3H7R','BUFX0P5H7R'),(name,c['type'])
    assert set(c['connections'])=={'A','Y'}
    aliases[c['connections']['Y'][0]]=c['connections']['A'][0]
def resolve(bit):
    visited=set()
    while bit in aliases:
        assert bit not in visited
        visited.add(bit);bit=aliases[bit]
    return bit
assert not set(gc)-set(nc)
for name,c in gc.items():
    n=nc[name]
    assert n['type']==c['type'] or (
        c['type']=='NOR4BX0P7H7R' and n['type']=='NOR4BX2H7R')
    if n['type']!=c['type']:upsized.append(name)
    assert n['parameters']==c['parameters']
    assert set(c['connections'])==set(n['connections'])
    for pin,bits in c['connections'].items():
        assert [resolve(x) for x in bits]==[resolve(x) for x in n['connections'][pin]],(name,pin)
assert gold['ports']==gate['ports']
# Prove buffer identity and the upsized gate truth table using the actual
# Liberty Boolean models. All sequential cells were checked unchanged above.
test=out/'repair_cells.v'
test.write_text("""module repair_cells(input A, B, C, D, AN, output ok);
wire b0,b3,y0,y2;
BUFX0P5H7R b_0(.A(A),.Y(b0));
BUFX3H7R b_3(.A(A),.Y(b3));
NOR4BX0P7H7R g_0(.B(B),.C(C),.D(D),.AN(AN),.Y(y0));
NOR4BX2H7R g_2(.B(B),.C(C),.D(D),.AN(AN),.Y(y2));
assign ok=(b0==A)&&(b3==A)&&(y0==y2);
endmodule
""")
log=yosys([f'read_liberty -ignore_miss_func {TT}',f'read_verilog {test}',
           'hierarchy -top repair_cells','proc','flatten','opt',
           'sat -verify -prove ok 1'],out,'repair_cells_proof')
assert 'SUCCESS' in log
result={'original_cells_checked':len(gc),'identity_buffers_proven':len(extra),
        'upsized_cells_proven':len(upsized),'port_connections_identical':True,
        'repaired_netlist_sha256':hashlib.sha256((out/'minidemo.v').read_bytes()).hexdigest()}
(out/'repair_check.json').write_text(json.dumps(result,indent=2)+'\n')
print(result)
