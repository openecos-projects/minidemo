#!/usr/bin/env python3
"""Audit machine-control induction, source identity, assumptions and witnesses."""
import json,re,subprocess
from pathlib import Path
import machine
import machine_controls as controls
from csr_generate import ROOT,sha
from csr_pipeline import TOOLS
from csr_retirement_audit import proof,current,read


def audit():
    files,macros=machine.inputs()
    row=read(machine.OUT/'results.json');current(row['sources'])
    model=machine.OUT/'prove/model/design_smt2.smt2'
    # Each assertion must survive in the exact generated model. Counts are
    # pinned here after the source/property review; source/config hashes also
    # bind the proof to current production RTL and pinned ISA model files.
    certificate=proof(machine.OUT,files,macros,machine.configuration(files,macros),
        [machine.PROPERTIES,Path(machine.__file__)],184,1)
    record=read(controls.OUT/'results.json');current(record['sources'])
    expected_sources={str(p):sha(p) for p in [*files,macros,machine.PROPERTIES,Path(machine.__file__),Path(controls.__file__)]}
    assert record['sources']==expected_sources
    assert [r['name'] for r in record['checks']]==['covers',*controls.MUTATIONS]
    reached=0;negatives=[]
    for r in record['checks']:
        name=r['name'];job=controls.OUT/name
        expected='PASS' if name=='covers' else 'FAIL'
        assert r['status']==expected and r['returncode']==(0 if name=='covers' else 2)
        assert (job/'status').read_text().split()[0]==expected
        sources=controls.prepared(name,files)
        assert r['sources']=={str(p):sha(p) for p in [*sources,macros]}
        for p in [*sources,macros]:assert sha(job/'src'/p.name)==sha(p),p
        assert job.with_suffix('.sby').read_text()==controls.configuration(name,sources,macros)
        assert sha(job.with_suffix('.sby'))==r['config_sha256']
        assert sha(job/'logfile.txt')==r['log_sha256']
        btor=job/'model/design_btor.btor';assert sha(btor)==r['model_sha256']
        bad=[l for l in btor.read_text().splitlines() if re.match(r'^\d+ bad ',l)]
        witnesses=sorted((job/'engine_0').glob('trace*.wit'))
        assert len(witnesses)==(controls.covers()[1] if name=='covers' else 1)
        assert r['witnesses']=={p.name:sha(p) for p in witnesses}
        seen=set()
        for wit in witnesses:
            header=wit.read_text().splitlines()[:2]
            assert header[0]=='sat' and re.fullmatch(r'b\d+',header[1]);seen.add(header[1])
            prop=bad[int(header[1][1:])]
            assert 'rv32_core_csr_observed.sv:' in prop,prop
            replay=subprocess.run([TOOLS/'btorsim','-c',btor,wit],capture_output=True,text=True,timeout=60)
            assert replay.returncode==0,(wit,replay.stderr)
        if name=='covers':
            assert len(bad)==controls.covers()[1] and seen=={f'b{i}' for i in range(len(bad))}
            reached=len(witnesses)
        else:negatives.append(dict(name=name,violated_property=prop))
    assert reached==23 and len(negatives)==6
    result=dict(status='PASS',proof_method='UNBOUNDED_INDUCTION',certificate=certificate,
        reports={str(p):sha(p) for p in [machine.OUT/'results.json',controls.OUT/'results.json']},
        sources={**row['sources'],**record['sources']},validator_sha256=sha(Path(__file__)),
        proof_auditor_sha256=sha(Path(__file__).with_name('csr_retirement_audit.py')),
        cover_replays=reached,rtl_negative_controls=negatives,datapath_cuts=[],
        assumptions=['Initial synchronous reset','Single-clock sampling convention',
                     'Legal one-outstanding bus response model; arbitrary payload, error and wait'],
        scope='Actual-core decode validity, exception priority and causes/values, memory-fault retirement, '
              'machine IRQ enable/priority/direct-vectored entry, aligned PCs, FENCE ordering, '
              'FENCE.I redirect and WFI-as-NOP semantics. Uses pinned RVFI ISA predicates plus SYSTEM/FENCE '
              'encodings, asserted pipeline relations and independent retirement history. '
              'CSR state effects and arithmetic results have separate certificates. '
              'No fairness or full instruction-set liveness claim; no official certification award.')
    (machine.OUT/'acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('MACHINE_CONTROL_ACCEPTANCE_PASS covers=23 rtl_negative=6')
    return result


if __name__=='__main__':audit()
