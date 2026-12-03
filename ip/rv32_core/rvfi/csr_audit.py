#!/usr/bin/env python3
"""Audit CSR tuple source restoration, independent tests and formal evidence."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import argparse
import json
from pathlib import Path
import re
import subprocess
from csr_generate import ROOT,OUT,RTL,CSRS,sha
from csr_run import inputs,coverage
from csr_stress import program
from csr_negative import MUTATIONS
from csr_bank_formal import harness
from csr_core_formal import generate as formal_inputs,configuration

TOOLS=Path(str(formal_bin()))


def read(path):return json.loads(path.read_text())
def current(mapping):
    for name,digest in mapping.items():assert sha(Path(name))==digest,name


def replays(job,row,count):
    model=job/'model/design_btor.btor';assert sha(model)==row['model_sha256']
    traces=sorted((job/'engine_0').glob('trace*.wit'))
    assert len(traces)==count and row['witnesses']=={p.name:sha(p) for p in traces}
    for witness in traces:
        run=subprocess.run([TOOLS/'btorsim','-c',model,witness],capture_output=True,text=True,timeout=60)
        assert run.returncode==0,(witness,run.stderr)
    if count>1:assert {p.read_text().splitlines()[1] for p in traces}=={f'b{k}' for k in range(count)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--allow-incomplete',action='store_true')
    args=parser.parse_args();reports={}
    def report(path):
        reports[str(path)]=sha(path);return read(path)
    observed=report(OUT/'observations.json');current(observed['sources']);current(observed['generated'])
    # inputs regenerates exact observational copies, including byte-for-byte
    # restoration assertions for every original core/bank functional statement.
    expected=inputs()
    current(observed['generated'])
    assert observed['functional_source_restored_exactly'] and observed['csrs']==[list(row) for row in CSRS]
    assert len(CSRS)==77 and len({a for _,a,_ in CSRS})==77
    macros=(ROOT/'build/tools-src/riscv-formal/checks/rvfi_macros.vh').read_text()
    for name,address,width in CSRS:
        assert re.search(r'csr_mindex_'+name+rf" = 12'h{address:03X};",macros)
        if width==64:
            assert re.search(r'csr_mindex_'+name+rf"h = 12'h{address+0x80:03X};",macros)
        field=re.search(r'wire \[`RISCV_FORMAL_NRET \* ([^\]]+)\] rvfi_csr_'+name+'_rdata;',macros)
        assert field and field[1]==('64 - 1 : 0' if width==64 else '`RISCV_FORMAL_XLEN - 1 : 0')
    totals={}
    for profile,expected_count in [('core',100),('arch',160)]:
        built=report(OUT/profile/'build_manifest.json');assert built['inputs']==expected
        assert sha(OUT/profile/'Vrv32_core')==built['binary_sha256']
        record=report(OUT/profile/'results.json');assert record['build']==built and record['status']=='PASS'
        assert len(record['tests'])==expected_count and record['native_cycles_identical']
        native=read(ROOT/('build/rv32_core/results.json' if profile=='core' else 'build/rv32_core/arch/results.json'))['tests']
        for row,reference in zip(record['tests'],native):
            logpath=Path(row['log_file']);assert sha(logpath)==row['log_sha256']
            log=logpath.read_text();assert coverage(log)==row['coverage']
            assert 'Assertion failed' not in log and 'FAIL' not in log
            if profile=='core':
                assert row['result']==reference['result']
                assert row['image_sha256']==reference['image_sha256']==sha(Path(row['image']))
                assert (row['waits'],row['bus_seed'])==(reference['waits'],reference['bus_seed'])
            else:
                assert (row['test'],row['waits'],row['elf_sha256'])==(reference['test'],reference['waits'],reference['elf_sha256'])
                assert row['result'].split(' cycles=')[1]==reference['result'].split(' cycles=')[1]
            for key,value in row['coverage'].items():
                totals[key]=(totals.get(key,0)|value) if key in ['forms','reads','writes'] else totals.get(key,0)+value
    stress=report(OUT/'stress/results.json');assert stress['status']=='PASS' and stress['inputs']==expected
    assert stress['script_sha256']==sha(Path(__file__).with_name('csr_stress.py'))
    assembly,matrix=program()
    assert (OUT/'stress/stress.S').read_text()==assembly and stress['matrix']==matrix
    assert sha(OUT/'stress/stress.S')==stress['program_sha256']
    assert sha(OUT/'stress/stress.bin')==stress['image_sha256']
    assert stress['binary_sha256']==sha(OUT/'arch/Vrv32_core')
    assert len(matrix)==8192 and sum(row['expected_trap'] for row in matrix)==7981
    assert len(stress['tests'])==2
    for waits,row in enumerate(stress['tests']):
        path=OUT/f'stress/waits_{waits}.log';assert sha(path)==row['log_sha256']
        seen=coverage(path.read_text());assert seen==row['coverage'] and row['waits']==waits
        assert seen['traps']==seen['returns']==7981 and seen['forms']==63
        assert seen['reads']==(1<<77)-1
        assert seen['writes']==sum(1<<i for i,(_,a,_) in enumerate(CSRS) if a>>10!=3)
        assert 'TEST PASSED' in path.read_text() and 'TEST FAILED' not in path.read_text()
    negative=report(OUT/'negative/results.json');assert negative['status']=='PASS' and negative['inputs']==expected
    assert negative['script_sha256']==sha(Path(__file__).with_name('csr_negative.py'))
    assert negative['stress_report_sha256']==sha(OUT/'stress/results.json')
    assert {row['name'] for row in negative['checks']}==set(MUTATIONS)
    original=(OUT/'rv32_core_csr_observed.sv').read_text()
    for row in negative['checks']:
        before,after=MUTATIONS[row['name']];assert original.count(before)==1
        base=OUT/'negative'/row['name'];source=base/'rv32_core_csr_observed.sv'
        assert source.read_text()==original.replace(before,after)
        assert sha(source)==row['source_sha256'] and sha(base/'Vrv32_core')==row['binary_sha256']
        assert sha(base/'test.log')==row['log_sha256'] and row['returncode']!=0
        text=(base/'test.log').read_text()
        assert 'Assertion failed' in text and 'rv32_csr_check.sv' in text and 'ACT_PASS' not in text
        command=read(OUT/'arch/build_manifest.json')['command'].copy()
        command[command.index(str(OUT/'rv32_core_csr_observed.sv'))]=str(source)
        command[command.index('--Mdir')+1]=str(base)
        assert command==row['command']
    bank=report(OUT/'bank_formal/results.json');current(bank['sources'])
    assert (OUT/'bank_formal/contract.sv').read_text()==harness()
    assert len(bank['checks'])==3
    for row in bank['checks']:
        name=row['name'];job=OUT/'bank_formal'/name
        wanted='FAIL' if name=='negative' else 'PASS'
        assert row['status']==wanted and row['returncode']==(2 if name=='negative' else 0)
        assert (job/'status').read_text().split()[0]==wanted
        assert sha(job.with_suffix('.sby'))==row['config_sha256'];current(row['files'])
        for file,digest in row['files'].items():assert sha(job/'src'/Path(file).name)==digest
        if name=='prove':
            model=job/'model/design_smt2.smt2';assert sha(model)==row['model_sha256']
            text=model.read_text()
            assert text.count('; yosys-smt2-assert ')==90 and text.count('; yosys-smt2-assume ')==4
            assumes=[line for line in text.splitlines() if line.startswith('; yosys-smt2-assume ')]
            assert sum('$auto$formalff.cc:' in line for line in assumes)==3
            assert sum('contract.sv:' in line for line in assumes)==1
            log=(job/'logfile.txt').read_text()
            assert 'returned pass for basecase' in log and 'returned pass for induction' in log
        else:replays(job,row,8 if name=='cover' else 1)
    pending=[];core=report(OUT/'core_formal/results.json');current(core['sources'])
    files,macros,formal_sources=formal_inputs();assert formal_sources==core['sources']
    assert len(core['checks'])==2
    for row in core['checks']:
        name=row['name'];job=OUT/'core_formal'/name
        assert job.with_suffix('.sby').read_text()==configuration(name,files,macros)
        assert sha(job.with_suffix('.sby'))==row['config_sha256']
        assert sha(job/'logfile.txt')==row['log_sha256']
        assert (job/'status').read_text().split()[0]==row['status']
        for file in [*files,macros]:assert sha(job/'src'/file.name)==sha(file)
        assert row['status'] in ['PASS','TIMEOUT'],row
        if row['status']=='TIMEOUT':pending.append(dict(task=name,status='TIMEOUT',depth=24));continue
        assert row['returncode']==0
        assert sha(job/'model/design_btor.btor')==row['model_sha256']
        if name=='covers':replays(job,row,3)
    # Preserve the direct BMC result as evidence. An actual-core induction of
    # the complete original monitor discharges its pending safety obligation.
    direct_bmc_pending=pending.copy();retirement=None
    if (OUT/'retirement_formal/results.json').exists():
        from csr_retirement_audit import audit
        retirement=audit()
        report(OUT/'retirement_acceptance.json')
        assert retirement['full_core_csr_closed']
        pending=[]
    result=dict(status='PASS_DEVELOPMENT',inputs=expected,reports=reports,validator_sha256=sha(Path(__file__)),
        csr_tuples=77,csr_addresses=108,spike_tests=100,act4_tests=160,coverage=totals,
        all_address_stress=dict(configurations=2,csr_addresses_per_access_kind=4096,traps_per_run=7981,forms=6),
        bank_unbounded_proof='PASS',bank_covers=8,bank_negative=1,monitor_negative=4,
        direct_bmc_pending=direct_bmc_pending,core_formal_pending=pending,retirement=retirement,
        scope='Complete implemented CSR tuples; independent simulation, bank proof and actual-core CSR induction '
            'when retirement is present; no complete privileged ISA certification')
    (OUT/'acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('CSR_RVFI_ACCEPTANCE_PASS tuples=77 Spike=100 ACT4=160 stress=2 bank_proof=PASS negatives=5',
          'core_formal_pending='+str(len(pending)))
    assert not pending or args.allow_incomplete,'full-core CSR formal task remains unfinished'


if __name__=='__main__':main()
