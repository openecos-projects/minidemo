#!/usr/bin/env python3
"""Reject stale/mixed-source acceptance outputs and bind original hashes."""
import hashlib,json,pathlib
P=pathlib.Path(__file__).resolve().parents[1];ROOT=P.parents[1];B=P/'build'
sha=lambda p:hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
load=lambda p:json.loads(pathlib.Path(p).read_text())
original=load(P/'baseline/source_hashes.json')
for name,digest in original.items():assert sha(ROOT/name)==digest,('Original changed',name)
names=['rtl_5000_0','rtl_1667_0','rtl_5000_0_be','gate_1667_0','gate_1334_0','baseline_focus_5000_0','baseline_overflow_5000_0','rtl_5000_1','rtl_5000_2','rtl_5000_3']
results={}
for name in names:
 r=load(B/(name+'.json'));expect='EXPECTED_FAILURE' if name.startswith('baseline') or name[-1] in '123' else 'PASS'
 assert r['result']==expect,(name,r['result']);results[name]=r
for name in ['fifo_results','divisor_results','equivalence/result','mapped_equivalence/result','performance/results','timing_limit/results','lint']:
 results[name]=load(B/(name+'.json'))
for name,result in results.items():
 for filename,digest in result['files'].items():assert sha(filename)==digest,('Stale result',name,filename)
for n in ('baseline','optimized'):
 data=load(B/n/'inputs.json');assert sha(B/n/'mapped.v')==data['netlist'];assert sha(P/'sim/synth.py')==data['script'];assert sha(P/'constraints/core.sdc')==data['sdc']
 for group in ('rtl','liberties'):
  for filename,digest in data[group].items():assert sha(filename)==digest,(n,filename)
 rows=load(B/n/'timing.json');assert len(rows)==42
 assert all(r['hold_ns']>=0 and r['slew_violations']==0 for r in rows)
 results[n+'_synthesis']={'inputs':data,'stats':load(B/n/'stats.json'),'timing':rows,'buffer_proof':load(B/n/'buffer_proof.json')}
runtime=[*sorted((P/'rtl').glob('*')),*sorted((P/'sim').glob('*.py')),*sorted((P/'sim').glob('*.sv')),*sorted((P/'constraints').glob('*')),*sorted(P.glob('*.md')),P/'Makefile',P/'files.f']
manifest={'original_source_hashes':original,'runtime_hashes':{str(p.relative_to(P)):sha(p) for p in runtime},'results':results}
(B/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print('MANIFEST_PASS files',len(runtime),'simulation cases',len(names),'original UART unchanged')
