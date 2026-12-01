#!/usr/bin/env python3
"""Check result provenance and audit the current SPI implementation."""
import hashlib
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'eval/yosys/out'
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
vendor=json.loads((ROOT/'build/vendor_flash/summary.json').read_text())
net_hash=digest(OUT/'fast_read_io/mapped_netlist.v')
assert vendor['rtl_sha256']==digest(ROOT/'rtl/spi_fast/spi_flash.v')
assert vendor['netlist_sha256']==net_hash
rows=[]
for p in sorted((OUT/'corners_io').glob('*/summary.json')):
    for r in json.loads(p.read_text()):
        assert r['netlist_sha256']==net_hash, p
        r['corner']=p.parent.name; rows.append(r)
assert len(rows)==56
for r in rows:
    if (r['frequency_sck_mhz']==90 and r['io_model']=='n25q_board') or (
            r['frequency_sck_mhz']==108 and r['io_model']=='n25q_model'):
        assert r['max_transition_violations']==0
        assert all(v>=0 for k,v in r.items() if k.endswith('slack_ns') and v is not None),r
proof=(OUT/'fast_read_io/equivalence.log').read_text()
assert 'Equivalence successfully proven!' in proof
positives=[r for r in vendor['results'] if not r['expected_detector']]
negatives=[r for r in vendor['results'] if r['expected_detector']]
read_count=sum(int(re.search(r'reads=(\d+)',r['summary'])[1]) for r in positives)
reset_count=sum(int(re.search(r'resets=(\d+)',r['summary'])[1]) for r in positives)
d=json.loads((OUT/'fast_read_io/mapped_stats.json').read_text())['design']
points=int(re.search(r'Of those cells (\d+) are proven and 0 are unproven',proof)[1])
result={'rtl_sha256':digest(ROOT/'rtl/spi_fast/spi_flash.v'),'netlist_sha256':net_hash,
        'area':d['area'],'cells':d['num_cells'],'buffer_equivalence_points':points,
        'vendor_reads':read_count,'vendor_resets':reset_count,'negative_cases':len(negatives)}
(OUT/'fast_read_io/validated_summary.json').write_text(json.dumps(result,indent=2)+'\n')
print('STANDALONE_AUDIT_PASS; documentation: sim/acceptance/REPORT.md')
