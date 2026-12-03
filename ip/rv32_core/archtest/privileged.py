#!/usr/bin/env python3
"""Run and audit pinned ACT4 machine-mode tests against Sail-generated ELFs."""
import argparse
from collections import Counter
import concurrent.futures
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[3]
BASE=ROOT/'build/arch-test-priv'
CONFIG=BASE/'ecos-rv32imc'
ELFS=CONFIG/'elfs'
OUT=ROOT/'build/rv32_core/privileged'
PIN='ecaf47bdbbd0b68589e688b4e180f36169158798'
EXPECTED={'Exceptions':5,'InterruptsSm':8,'Sm':27}
PROFILES=['arch','arch_gate','arch_rvfi']
sys.path.insert(0,str(ROOT/'ip/rv32_core/sim'))
import run_arch
from build_manifest import validate


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text())
def hashes(paths):return {str(p.relative_to(ROOT)):sha(p) for p in sorted(paths)}
def current(mapping):
    for n,d in mapping.items():assert sha(ROOT/n)==d,n


def inputs():
    return [*sorted(Path(__file__).parent.glob('*.*')),ROOT/'tools/build_privtest.sh',
            ROOT/'tools/archtest_env.sh',ROOT/'tools/archtest_tools.json']


def site_inventory(elfs):
    """Compiled test labels identify config-empty tests; these are not hit counts."""
    result={}
    for elf in elfs:
        symbols=subprocess.check_output([ROOT/'build/gcc15/bin/riscv-none-elf-nm',elf],text=True)
        result[str(elf.relative_to(ELFS))]=sorted(line.split()[-1] for line in symbols.splitlines()
            if re.search(r' [tT] .*_cg_cp_',line))
    return result


def capture():
    repo=ROOT/'build/tools-src/riscv-arch-test'
    revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=repo,text=True).strip()
    assert revision==PIN
    subprocess.run(['git','diff','--exit-code','--quiet','HEAD'],cwd=repo,check=True)
    elfs=sorted(ELFS.rglob('*.elf'))
    assert dict(Counter(p.parent.name for p in elfs))==EXPECTED
    # Keep generated source, environment, Sail signatures and self-check data.
    artifacts=[*BASE.joinpath('tests').rglob('*.S'),*BASE.joinpath('tests/env').rglob('*'),
               *CONFIG.joinpath('env').rglob('*'),CONFIG/'test_list.md',*elfs]
    artifacts += [p for p in CONFIG.joinpath('build').rglob('*')
                  if p.suffix in ['.elf','.sig','.results','.log']]
    artifacts=[p for p in set(artifacts) if p.is_file()]
    for elf in elfs:
        name=elf.relative_to(ELFS).with_suffix('')
        log=CONFIG/'build'/name.with_suffix('.sig.log')
        assert 'SUCCESS' in log.read_text() and 'TEST SIGRUN' in log.read_text(),log
    result=dict(status='BUILT',act_revision=revision,sources=hashes(inputs()),
        artifacts=hashes(artifacts),suite_counts=EXPECTED,elfs=[str(p.relative_to(ROOT)) for p in elfs],
        compiled_test_labels=site_inventory(elfs),
        tools=hashes([ROOT/'build/sail/bin/sail_riscv_sim',ROOT/'build/gcc15/bin/riscv-none-elf-gcc',
                      ROOT/'build/gcc15/bin/riscv-none-elf-nm']))
    (BASE/'manifest.json').write_text(json.dumps(result,indent=2)+'\n')
    print('PRIVILEGED_ACT4_BUILT tests=40')


def run(profile):
    manifest=read(BASE/'manifest.json');current(manifest['sources']);current(manifest['artifacts']);current(manifest['tools'])
    assert manifest['sources']==hashes(inputs())
    built=validate(profile);target=OUT/profile;target.mkdir(parents=True,exist_ok=True)
    binary=ROOT/'build/rv32_core'/profile/'Vrv32_core';link=target/'Vrv32_core'
    if not link.exists():link.symlink_to(binary)
    assert link.is_symlink() and link.resolve()==binary.resolve()
    run_arch.ELFS=ELFS;run_arch.OUT=target
    elfs=[ROOT/n for n in manifest['elfs']];jobs=[(p,w) for p in elfs for w in [0,1]]
    def execute(item):
        row=run_arch.execute(item);name=item[0].stem+'_'+str(item[1])
        row.update(log_sha256=sha(target/(name+'.log')),image_sha256=sha(target/(name+'.bin')))
        return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:rows=list(pool.map(execute,jobs))
    assert validate(profile)==built and len(rows)==80
    result=dict(status='PASS',profile=profile,build=built,manifest_sha256=sha(BASE/'manifest.json'),
                runner_sha256=sha(Path(__file__)),tests=rows)
    (target/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print('PRIVILEGED_ACT4_PASS',profile,'tests=80')


def audit():
    manifest=read(BASE/'manifest.json')
    assert manifest['status']=='BUILT' and manifest['act_revision']==PIN and manifest['suite_counts']==EXPECTED
    assert manifest['sources']==hashes(inputs())
    current(manifest['sources']);current(manifest['artifacts']);current(manifest['tools'])
    elfs=sorted(ELFS.rglob('*.elf'));assert manifest['elfs']==[str(p.relative_to(ROOT)) for p in elfs]
    assert dict(Counter(p.parent.name for p in elfs))==EXPECTED
    sites=site_inventory(elfs);assert manifest['compiled_test_labels']==sites
    active=[n for n,labels in sites.items() if labels];empty=[n for n,labels in sites.items() if not labels]
    assert len(active)==30 and len(empty)==10
    baseline=None;reports={}
    for profile in PROFILES:
        target=OUT/profile;path=target/'results.json';record=read(path)
        reports[str(path.relative_to(ROOT))]=sha(path)
        assert record['status']=='PASS' and record['profile']==profile
        assert record['build']==validate(profile) and record['runner_sha256']==sha(Path(__file__))
        assert record['manifest_sha256']==sha(BASE/'manifest.json')
        assert len(record['tests'])==80
        expected=[(str(p.relative_to(ELFS)),w) for p in elfs for w in [0,1]]
        assert [(r['test'],r['waits']) for r in record['tests']]==expected
        comparison=[]
        for row in record['tests']:
            name=Path(row['test']).stem+'_'+str(row['waits']);log=target/(name+'.log')
            assert row['elf_sha256']==sha(ELFS/row['test'])
            assert row['log_sha256']==sha(log) and row['image_sha256']==sha(target/(name+'.bin'))
            text=log.read_text();assert row['result'] in text and 'TEST PASSED' in text
            assert not re.search(r'ACT_FAIL|TEST FAILED|Assertion failed',text)
            comparison.append((row['test'],row['waits'],row['elf_sha256'],row['image_sha256'],row['result'].split(' cycles=')[1]))
        if baseline is None:baseline=comparison
        else:assert comparison==baseline,'RTL/gate/RVFI retirement or cycle mismatch'
    result=dict(status='PASS',reports=reports,manifest_sha256=sha(BASE/'manifest.json'),
                validator_sha256=sha(Path(__file__)),tests_per_layer=80,suite_counts=EXPECTED,
                tests_with_compiled_cases=len(active),configuration_empty_tests=empty,
                compiled_test_labels=sum(map(len,sites.values())),
                layers=PROFILES,cycle_and_retirement_identical=True,
                scope='Pinned upstream ACT4 Sm/Exceptions/InterruptsSm tests applicable to the configured M-only '
                      'RV32IMC hart, with Sail 0.16 reference signatures and both native-bus wait modes. '
                      'Lower privilege and unsupported-extension cases are conditionally excluded by upstream '
                      'tests. Passing selected suites is not an official certification award or an exhaustive ISA proof.')
    (OUT/'acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('PRIVILEGED_ACT4_ACCEPTANCE_PASS tests_per_layer=80 active_elfs=30 config_empty_elfs=10 layers=3')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['capture','run','audit'])
    parser.add_argument('--profile',choices=PROFILES,default='arch')
    args=parser.parse_args()
    if args.action=='run':run(args.profile)
    elif args.action=='capture':capture()
    else:audit()
