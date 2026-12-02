#!/usr/bin/env python3
"""Audit CSR/counter equivalence, reachable witnesses and real CX55 regression."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
BASE=ROOT/'build/rv32_core'
TOOLS=Path(str(formal_bin()))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def current(mapping):
    for name,digest in mapping.items():assert sha(Path(name))==digest,name
def replay(model,trace):
    run=subprocess.run([TOOLS/'btorsim','-c',model,trace],text=True,capture_output=True,timeout=60)
    assert run.returncode==0,(trace,run.stderr)
def proof(base,row):
    assert (base/'status').read_text().split()[0]=='PASS'
    assert sha(base.with_suffix('.sby'))==row['config_sha256']
    log=(base/'logfile.txt').read_text()
    assert 'returned pass for basecase' in log and 'returned pass for induction' in log
    assert sha(base/'model/design_smt2.smt2')==row['model_sha256']
def witnesses(base,row,expected):
    model=base/'model/design_btor.btor';assert sha(model)==row['model_sha256']
    traces=sorted((base/'engine_0').glob('trace*.wit'));assert len(traces)==len(row['witnesses'])==expected
    hashes={w['sha256'] for w in row['witnesses']};props=set()
    for trace in traces:
        assert sha(trace) in hashes;replay(model,trace);props.add(trace.read_text().splitlines()[1])
    if expected==5:assert props=={f'b{i}' for i in range(5)}

def main():
    reports={};directory=BASE/'formal_counter';p=directory/'results.json';data=json.loads(p.read_text())
    current(data['sources']);reports[str(p)]=sha(p)
    assert {(r['chunk'],r['mode']) for r in data['checks']}=={(c,m) for c in [4,8,16] for m in ['prove','cover']}
    for row in data['checks']:
        assert row['status']=='PASS' and row['returncode']==0
        base=directory/f'chunk{row["chunk"]}_{row["mode"]}'
        assert sha(base.with_suffix('.sby'))==row['config_sha256'] and (base/'status').read_text().split()[0]=='PASS'
        for name,digest in data['sources'].items():
            if Path(name).suffix=='.sv':assert sha(base/'src'/Path(name).name)==digest
        if row['mode']=='prove':proof(base,row)
        else:witnesses(base,row,5)
    row=data['negative_control'];base=directory/'negative'
    assert row['status']=='FAIL_EXPECTED' and (base/'status').read_text().split()[0]=='FAIL'
    assert sha(base.with_suffix('.sby'))==row['config_sha256']
    model=base/'model/design_btor.btor';assert sha(model)==row['model_sha256']
    source=ROOT/'ip/rv32_core/rtl/rv32_counter64.sv';mutant=directory/'broken_carry.sv'
    old="{{(CHUNK-1){1'b0}},carry[part-1]}";assert source.read_text().count(old)==1
    assert mutant.read_text()==source.read_text().replace(old,"{CHUNK{1'b0}}")
    assert sha(mutant)==sha(base/'src/broken_carry.sv')
    assert row['witnesses']
    for name,digest in row['witnesses'].items():
        trace=base/'engine_0'/name;assert sha(trace)==digest;replay(model,trace)
    directory=BASE/'formal_csr';p=directory/'results.json';data=json.loads(p.read_text())
    current(data['sources']);current(data['generated']);reports[str(p)]=sha(p)
    assert {r['name'] for r in data['checks']}=={'prove','cover','negative'}
    for row in data['checks']:
        name=row['name'];expected='FAIL' if name=='negative' else 'PASS';base=directory/name
        assert row['status']==expected and row['returncode']==(2 if name=='negative' else 0)
        assert (base/'status').read_text().split()[0]==expected and sha(base.with_suffix('.sby'))==row['config_sha256']
        files=[directory/('bad_inhibit.sv' if name=='negative' else 'rv32_csr.sv'),directory/'csr_reference.sv',
               ROOT/'ip/rv32_core/rtl/rv32_counter64.sv',ROOT/'ip/rv32_core/formal/csr_equiv.sv']
        for source in files:assert sha(source)==sha(base/'src'/source.name)
        if name=='prove':proof(base,row)
        else:witnesses(base,row,1 if name=='negative' else 5)
    gate=BASE/'csr_gate';p=gate/'manifest.json';data=json.loads(p.read_text());current(data['inputs']);reports[str(p)]=sha(p)
    assert data['status']=='PASS' and data['rtl_gate_equal']
    for name,digest in data['outputs'].items():
        path=gate/'obj'/name if name=='Vrv32_csr' else gate/name
        assert sha(path)==digest,name
    assert sha(gate/'rtl_obj/Vrv32_csr')==data['rtl_binary_sha256']
    assert (gate/'test.log').read_bytes()==(gate/'rtl_test.log').read_bytes()
    result=(gate/'test.log').read_text().strip()
    assert result=='CSR_PASS counter_cycles=253641 carry_boundaries=65 inhibit_modes=4'
    (BASE/'csr_acceptance.json').write_text(json.dumps(dict(status='PASS',reports=reports,inductive_proofs=4,
        cover_replays=20,negative_controls=2,rtl_gate_result=result,validator_sha256=sha(Path(__file__)),
        scope='arbitrary CSR inputs after initial reset, reference state/output equivalence and independent 64-bit arithmetic; no privileged ISA certification or SDF'),indent=2)+'\n')
    print('CSR_ACCEPTANCE_PASS proofs=4 covers=20 negative_controls=2 RTL_GATE_EQUAL')
if __name__=='__main__':main()
