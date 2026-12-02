#!/usr/bin/env python3
"""Run existing Spike/ACT4 programs with full CSR tuples and a state monitor."""
import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from csr_generate import ROOT,OUT,RTL,generate_csr,sha
from models import generate_models


def sources():
    files=[p for p in sorted(RTL.glob('*.sv')) if p.stem not in ['rv32_core','rv32_csr']]
    files+=list(generate_csr())
    files+=[ROOT/'ip/rv32_core/rvfi'/n for n in ['rv32_rvfi.sv','rv32_rvfi_check.sv']]
    models=generate_models()
    files+=[models/'isa_rv32imc.v']+[models/f'insn_{n}.v' for n in (models/'isa_rv32imc.txt').read_text().split()]
    return files


def inputs():
    files=sources()+[ROOT/'ip/rv32_core/rvfi'/n for n in
        ['csr_generate.py','csr_check.sv.in','csr_run.py','generate.py','models.py','vendor.vlt']]
    files+=[RTL/'rv32_core.sv',RTL/'rv32_csr.sv',OUT/'include/Vrv32_core.h',
        ROOT/'ip/rv32_core/sim/core_test.cpp',ROOT/'ip/rv32_core/sim/reference.hpp',ROOT/'ip/rv32_core/sim/arch_test.cpp']
    return {str(p):sha(p) for p in files}


def compile_profile(profile,files,initial):
    out=OUT/profile;out.mkdir(parents=True,exist_ok=True)
    flags='-std=c++20 -I'+str(OUT/'include');libs=''
    if profile=='core':
        sb=ROOT/'build/spike-build';ss=ROOT/'build/tools-src/spike'
        flags+=' '+' '.join('-iquote '+str(p) for p in [sb,*[ss/n for n in ['riscv','fesvr','softfloat']]])
        libs='-Wl,--start-group '+' '.join(str(sb/f'lib{n}.a') for n in ['riscv','disasm','softfloat','fesvr','fdt'])+' -Wl,--end-group -lpthread -ldl'
    command=['verilator','--cc','--exe','--build','-j','4','--assert','-Wall','--top-module','rv32_csr_checked',
        '-GRESET_PC=2147483648','-DECOS_RVFI_CHECK','-DRISCV_FORMAL_XLEN=32','-DRISCV_FORMAL_ILEN=32',
        '-DRISCV_FORMAL_ALIGNED_MEM','-DRISCV_FORMAL_COMPRESSED','-Wno-DECLFILENAME','-Wno-UNUSEDSIGNAL','-Wno-UNUSEDPARAM',
        ROOT/'ip/rv32_core/rvfi/vendor.vlt','-MAKEFLAGS','CXX=/usr/bin/g++ LINK=/usr/bin/g++',
        '--Mdir',out,'-o','Vrv32_core','-CFLAGS',flags]
    if libs:command+=['-LDFLAGS',libs]
    command += [*files,ROOT/'ip/rv32_core/sim'/('core_test.cpp' if profile=='core' else 'arch_test.cpp')]
    with (out/'build.log').open('w') as log:
        run=subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
    assert run.returncode==0,(profile,(out/'build.log').read_text()[-6000:])
    assert inputs()==initial
    manifest=dict(inputs=initial,binary_sha256=sha(out/'Vrv32_core'),
        command=list(map(str,command)),verilator=subprocess.check_output(['verilator','--version'],text=True).strip())
    (out/'build_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print('CSR_BUILD_PASS',profile,flush=True)


def coverage(log):
    match=re.search(r'RVFI_CSR_COVER packets=(\d+) csr=(\d+) traps=(\d+) returns=(\d+) interrupts=(\d+) forms=([0-9a-f]+) reads=([0-9a-f]+) writes=([0-9a-f]+)',log)
    assert match,'missing CSR monitor completion'
    return {name:int(value,16 if index>=5 else 10) for index,(name,value) in enumerate(zip(
        ['packets','csr','traps','returns','interrupts','forms','reads','writes'],match.groups()))}


def test_profile(profile):
    out=OUT/profile;manifest=json.loads((out/'build_manifest.json').read_text())
    assert manifest['inputs']==inputs() and manifest['binary_sha256']==sha(out/'Vrv32_core')
    if profile=='core':
        native=json.loads((ROOT/'build/rv32_core/results.json').read_text())['tests']
        def execute(item):
            image=ROOT/'build/rv32_core/programs'/item['image']
            args=[out/'Vrv32_core',image,str(item['bus_seed']),str(item['waits']),str(item['expected_trap']),
                  str(int(item.get('continue_traps',False))),str(int(item.get('irq_mode',False)))]
            run=subprocess.run(args,cwd=ROOT,text=True,capture_output=True,timeout=120)
            log=run.stdout+run.stderr;path=out/f"test_{item['seed']}_{item['waits']}.log";path.write_text(log)
            assert run.returncode==0 and 'CORE_PASS' in log,log[-6000:]
            result='\n'.join(line for line in log.splitlines() if line.startswith(('CORE_PASS','IRQ_PASS')))
            assert result==item['result'] and sha(image)==item['image_sha256']
            return dict(image=str(image),image_sha256=sha(image),waits=item['waits'],bus_seed=item['bus_seed'],
                result=result,coverage=coverage(log),log_file=str(path),log_sha256=sha(path))
    else:
        native=json.loads((ROOT/'build/rv32_core/arch/results.json').read_text())['tests']
        sys.path.insert(0,str(ROOT/'ip/rv32_core/sim'))
        import run_arch
        run_arch.OUT=out
        def execute(item):
            elf=run_arch.ELFS/item['test'];row=run_arch.execute((elf,item['waits']))
            assert row['elf_sha256']==item['elf_sha256']
            assert row['result'].split(' cycles=')[1]==item['result'].split(' cycles=')[1]
            path=out/f"{elf.stem}_{item['waits']}.log"
            return dict(row,coverage=coverage(path.read_text()),log_file=str(path),log_sha256=sha(path))
    rows=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for row in pool.map(execute,native):
            rows.append(row);print('CSR_SIM_PASS',profile,len(rows),flush=True)
    assert manifest['inputs']==inputs()
    result=dict(profile=profile,build=manifest,tests=rows,status='PASS',native_cycles_identical=True)
    (out/'results.json').write_text(json.dumps(result,indent=2)+'\n')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',choices=['core','arch','all'],default='all')
    parser.add_argument('--phase',choices=['build','test','all'],default='all')
    args=parser.parse_args();files=sources();initial=inputs()
    profiles=['core','arch'] if args.profile=='all' else [args.profile]
    if args.phase!='test':
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda p:compile_profile(p,files,initial),profiles))
    if args.phase!='build':
        for profile in profiles:test_profile(profile)


if __name__=='__main__':main()
