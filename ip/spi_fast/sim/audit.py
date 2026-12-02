#!/usr/bin/env python3
"""Recheck source/artifact identity, real gate compilation and proof witnesses."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import hashlib,json,re,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
BASE=ROOT/'build/spi_fast'
TOOLS=Path(str(formal_bin()))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def current(mapping):
    for name,digest in mapping.items():assert sha(Path(name))==digest,name

def main():
    reports={};path=BASE/'acceptance/results.json';data=json.loads(path.read_text())
    current(data['sources']);current(data['outputs']);assert data['status']=='PASS'
    reports[str(path)]=sha(path);directory=path.parent
    compile_by_name={r['binary']:r for r in data['compilations']}
    assert len(compile_by_name)==7
    for name,row in compile_by_name.items():
        assert sha(directory/(name+'.vvp'))==row['binary_sha256']
        cmd=row['command'];gate=name=='gate';assert row['gate']==gate
        rtl=str(ROOT/'ip/spi_fast/rtl/spi_flash.v');mapped=str(directory/'mapped.v');cells=str(directory/'cells.v')
        assert (mapped in cmd)==gate and (cells in cmd)==gate and (rtl in cmd)==(not gate)
        assert ('-DGATE_NETLIST' in cmd)==gate and ('-Pflash_tb.GATE=1' in cmd)==gate
        assert str(ROOT/'sim/vendor/n25q/code/N25Qxxx.v') in cmd
    expected={f'rtl_data_{h}_{s}' for h in [10000,5000,4167,4000,3333,2778,2315] for s in [20261124,324508639]}
    expected|={f'{b}_reset_{h}' for b in ['rtl','gate'] for h in [5000,3333,2315]}
    expected|={f'gate_data_{h}' for h in [5000,3333,2315]}
    expected|={f'{b}_late_{h}_{d}' for b in ['rtl','gate'] for h,d in [(5000,8100),(3333,8100),(3333,11500),(2315,7000)]}
    expected|={f'negative_{i}' for i in range(1,6)}|{'negative_overspeed'}
    assert {r['name'] for r in data['tests']}==expected and len(data['tests'])==37
    completed=resets=0
    for row in data['tests']:
        log=directory/(row['name']+'.log');assert sha(log)==row['log_sha256'];text=log.read_text()
        binary=Path(row['command'][1]);assert sha(binary)==row['binary_sha256']
        assert binary.stem in compile_by_name
        if row['expected_detector']:
            assert row['returncode']!=0 and row['expected_detector'] in text
        else:
            assert row['returncode']==0 and re.search(r'ACCEPT_PASS .*',text)[0]==row['summary']
            assert not re.search(r'WARNING|ERROR|VIOLATION|FATAL|warning:|error:',text)
            counters=dict(re.findall(r'(\w+)=(\w+)',row['summary']))
            assert int(counters['accepted'])==int(counters['completed'])+int(counters['aborted'])
            if binary.stem=='gate':assert counters['states']==counters['reset_states']=='00'
            if '_reset_' in row['name']:
                assert counters['resets']=='5248' and counters['reset_sck']=='11'
                if binary.stem=='rtl':assert counters['reset_states']=='7f'
            else:assert counters['completed']=='2135'
            completed+=int(counters['completed']);resets+=int(counters['resets'])
    assert (completed,resets)==(118991,31488)
    path=BASE/'unit/results.json';data=json.loads(path.read_text());current(data['sources']);reports[str(path)]=sha(path)
    assert data['status']=='PASS' and len(data['tests'])==8
    assert sha(path.parent/'obj/Vspi_flash')==data['binary_sha256']
    for row in data['tests']:
        log=path.parent/f'{row["half_period_ps"]}_{row["flash_delay_ps"]}.log'
        assert sha(log)==row['log_sha256'] and log.read_text().strip()==row['summary']
        assert 'words=520' in row['summary'] and 'sequential_cycles_per_word=66.000' in row['summary']
    path=BASE/'sampling/results.json';data=json.loads(path.read_text());current(data['sources']);reports[str(path)]=sha(path)
    assert sha(path.parent/'spi_flash.v')==data['observed_sha256']
    assert sha(path.parent/'mutant.v')==data['mutant_sha256']
    assert {r['name'] for r in data['checks']}=={'prove','cover','negative'}
    count=0
    for row in data['checks']:
        name=row['name'];directory=path.parent/name;expected='FAIL' if name=='negative' else 'PASS'
        assert row['status']==expected and row['returncode']==(2 if name=='negative' else 0)
        assert (directory/'status').read_text().split()[0]==expected
        assert sha(path.parent/(name+'.sby'))==row['config_sha256']
        model=directory/'model'/('design_smt2.smt2' if name=='prove' else 'design_btor.btor')
        assert sha(model)==row['model_sha256']
        if name=='prove':
            log=(directory/'logfile.txt').read_text()
            assert 'returned pass for basecase' in log and 'returned pass for induction' in log
        else:
            assert len(row['witnesses'])==(2 if name=='cover' else 1)
            for witness in row['witnesses']:
                trace=Path(witness['file']);assert sha(trace)==witness['sha256']
                replay=subprocess.run([TOOLS/'btorsim','-c',model,trace],text=True,capture_output=True,timeout=60)
                assert replay.returncode==0,replay.stderr
                count+=1
    assert count==3
    record=dict(status='PASS',reports=reports,vendor_completed_reads=completed,reset_injections=resets,
        independent_oracle_reads=4160,negative_simulations=6,inductive_proofs=1,cover_witnesses=2,
        negative_witnesses=1,validator_sha256=sha(Path(__file__)),scope='digital RTL and functional mapped acceptance; no SDF, analog or physical signoff')
    (BASE/'acceptance.json').write_text(json.dumps(record,indent=2)+'\n')
    print('SPI_FAST_AUDIT_PASS vendor_reads=118991 resets=31488 independent_reads=4160 negative=6 inductive=1 witnesses=3')
if __name__=='__main__':main()
