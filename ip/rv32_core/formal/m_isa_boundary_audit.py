#!/usr/bin/env python3
"""Audit a result-contract proof without claiming the arithmetic-unit proof."""
import json
from pathlib import Path
import re
import subprocess
from m_isa_boundary import ROOT,OUT,TOOLS,CONTRACT,NAMES,sha,tasks,instrument,config,model_directory


def main():
    models=model_directory()
    report=json.loads((OUT/'results.json').read_text())
    sources=[Path(__file__).with_name('m_isa_boundary.py'),CONTRACT,
             ROOT/'ip/rv32_core/rvfi/models.py',models/'manifest.json']
    sources += [models/f'insn_{n}.v' for n in NAMES]
    assert report['sources']=={str(p):sha(p) for p in sources}
    assert len(report['checks'])==len(tasks())==24
    covers=negatives=proofs=0
    for task,row in zip(tasks(),report['checks']):
        assert all(row[k]==v for k,v in task.items())
        job=OUT/task['name'];cfg=job.with_suffix('.sby')
        expected='FAIL' if task['mode']=='negative' else 'PASS'
        assert row['status']==expected and row['returncode']==(2 if task['mode']=='negative' else 0)
        assert (job/'status').read_text().split()[0]==expected
        assert cfg.read_text()==config(task) and sha(cfg)==row['config_sha256']
        for name,body in instrument(task).items():
            assert (job/'src'/name).read_text()==body
            assert (OUT/(task['name']+'_input')/name).read_text()==body
            assert row['source_sha256'][name]==sha(job/'src'/name)
        assert row['spec_sha256']==sha(models/f"insn_{task['insn']}.v")==sha(job/'src'/f"insn_{task['insn']}.v")
        assert sha(job/'logfile.txt')==row['log_sha256']
        if task['mode']=='prove':
            model=job/'model/design_smt2.smt2';text=model.read_text()
            assert sha(model)==row['model_sha256']
            assert text.count('; yosys-smt2-assert ')==5
            assert text.count('; yosys-smt2-assume ')==0
            log=(job/'logfile.txt').read_text()
            assert 'returned pass for basecase' in log and 'returned pass for induction' in log
            proofs+=1
        else:
            model=job/'model/design_btor.btor';text=model.read_text()
            assert sha(model)==row['model_sha256']
            assert not re.search(r'^\d+ constraint ',text,re.M)
            witnesses=sorted((job/'engine_0').glob('trace*.wit'))
            assert row['witnesses']=={p.name:sha(p) for p in witnesses}
            assert len(witnesses)==(3 if task['mode']=='cover' else 1)
            ids=set()
            for witness in witnesses:
                header=witness.read_text().splitlines()[:2]
                assert header[0]=='sat' and re.fullmatch('b[0-9]+',header[1])
                ids.add(header[1])
                run=subprocess.run([TOOLS/'btorsim','-c',model,witness],capture_output=True,text=True,timeout=60)
                assert run.returncode==0,(witness,run.stdout,run.stderr)
            if task['mode']=='cover':
                assert ids=={'b0','b1','b2'};covers+=3
            else:
                bad=[line for line in text.splitlines() if re.match(r'\d+ bad ',line)]
                harness=instrument(task)['boundary.sv']
                location=next(i for i,line in enumerate(harness.splitlines(),1) if 'assert(spec_result==' in line)
                assert all(f'_boundary_sv_{location}_' in bad[int(n[1:])] for n in ids)
                negatives+=1
    assert (proofs,covers,negatives)==(8,24,8)
    result=dict(status='PASS',sources=report['sources'],report_sha256=sha(OUT/'results.json'),
                validator_sha256=sha(Path(__file__)),proofs=proofs,assumptions=0,
                cover_replays=covers,negative_controls=negatives,
                scope='Combinational all-input result-contract equality to eight pinned RVFI models, with no ALTOPS or assumptions. Includes flags, addresses, x0, PC, memory masks, signed division, overflow and zero division.',
                engines_proven=False,full_core_m_closed=False,
                remaining='Connect actual Booth/SRT transaction results to m_isa_contract and discharge every composition premise; this boundary theorem alone proves neither engines nor complete M instructions.')
    (OUT.parent/'m_isa_boundary_acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('M_ISA_BOUNDARY_ACCEPTANCE_PASS proofs=8 assumptions=0 covers=24 negatives=8 full_core_m_closed=False')


if __name__=='__main__':main()
