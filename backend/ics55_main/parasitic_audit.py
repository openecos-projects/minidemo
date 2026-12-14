#!/usr/bin/env python3
"""Check estimated SPEF coverage without performing parasitic extraction."""
import argparse
import collections
import json
import re
from common import ROOT, dump, manifest, run, sha, tool, verify


def audit(base):
    out=base/'parasitic_audit';out.mkdir()
    prior=base/'post_route/sta_10.tcl'
    source=prior.read_text();assert source.endswith('exit\n')
    tcl=out/'run.tcl'
    tcl.write_text(source[:-5]+'puts "PARASITIC_COVERAGE"\nreport_parasitic_annotation -report_unannotated\nexit\n')
    files=[prior,base/'post_route/estimated.spef',base/'physical/routed.odb',tcl,
           ROOT/'backend/ics55_main/common.py',__file__,
           *(base/'equivalence'/name for name in ['gate.json','library.json','stub.json'])]
    inputs=manifest(out,files)
    text=run([tool('openroad'),'-threads','2','-exit',tcl],out/'audit.log')
    coverage=text.split('PARASITIC_COVERAGE\n')[1]
    declared=re.search(r'Found (\d+) unannotated drivers\.',coverage)
    assert declared and 'Found 0 partially unannotated drivers.' in coverage
    pins=[s.strip() for s in coverage.splitlines() if s.startswith(' ')]
    assert len(pins)==int(declared[1])
    gate=json.loads((base/'equivalence/gate.json').read_text())['modules']['rv32_soc']
    library=json.loads((base/'equivalence/library.json').read_text())['modules']
    library.update(json.loads((base/'equivalence/stub.json').read_text())['modules'])
    loads=collections.defaultdict(list)
    for name,cell in gate['cells'].items():
        for port,d in library[cell['type']]['ports'].items():
            if d['direction']=='input':
                for bit in cell['connections'].get(port,[]):loads[bit].append(name+'/'+port)
    for name,d in gate['ports'].items():
        if d['direction']=='output':
            for bit in d['bits']:loads[bit].append('PORT:'+name)
    approved={}
    for pin in pins:
        name,port=pin.rsplit('/',1);cell=gate['cells'][name]
        assert library[cell['type']]['ports'][port]['direction']=='output',pin
        bits=cell['connections'].get(port,[])
        assert not any(loads[bit] for bit in bits),('Missing RC on a required connection',pin)
        approved[pin]='disconnected_output' if not bits else 'zero_load_output'
    verify(inputs)
    dump(out/'results.json',{'status':'PASS_REQUIRED_CONNECTION_COVERAGE',
        'unannotated_drivers':len(pins),'partially_unannotated_drivers':0,
        'missing_required_connections':0,'classification':dict(collections.Counter(approved.values())),
        'approved_unannotated_drivers':approved,'coverage_report':coverage,
        'log_sha256':sha(out/'audit.log'),'scope':'Annotation of estimated global-route SPEF; no extraction.'})
    print('PARASITIC_COVERAGE_PASS',dict(collections.Counter(approved.values())))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',required=True);a=p.parse_args()
    assert re.fullmatch(r'[A-Za-z0-9_-]+',a.run)
    audit(ROOT/'build/pdk_ics55_main'/a.run)
