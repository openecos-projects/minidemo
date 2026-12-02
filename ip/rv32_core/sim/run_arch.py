#!/usr/bin/env python3
"""Run unmodified ACT4 self-checking ELFs with Sail-produced expected data."""
import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
from build_manifest import validate

ROOT=Path(__file__).resolve().parents[3]
ELFS=ROOT/'build/arch-test/ecos-rv32imc/elfs'
OUT=ROOT/'build/rv32_core/arch'
BASE=0x80000000


def execute(item):
    elf,waits=item
    name=elf.stem;data=elf.read_bytes()
    assert data[:7]==b'\x7fELF\x01\x01\x01'
    entry,phoff=struct.unpack_from('<II',data,24)
    phentsize,phnum=struct.unpack_from('<HH',data,42)
    assert entry==BASE
    segments=[];end=0
    for index in range(phnum):
        kind,offset,vaddr,paddr,filesz,memsz,flags,align=struct.unpack_from('<8I',data,phoff+index*phentsize)
        if kind!=1:continue
        assert BASE<=paddr<=paddr+memsz<=BASE+16*1024*1024
        segments.append((paddr-BASE,data[offset:offset+filesz]));end=max(end,paddr-BASE+memsz)
    image=bytearray(end)
    for offset,content in segments:image[offset:offset+len(content)]=content
    symbols=subprocess.check_output([str(ROOT/'build/gcc15/bin/riscv-none-elf-nm'),str(elf)],text=True)
    tohost=int(re.search(r'^([0-9a-f]+)\s+\w\s+tohost$',symbols,re.M)[1],16)
    binary=OUT/f'{name}_{waits}.bin';binary.write_bytes(image)
    result=subprocess.run([str(OUT/'Vrv32_core'),str(binary),hex(tohost),'1267123',str(waits)],
                          text=True,capture_output=True,timeout=120)
    log=result.stdout+result.stderr;(OUT/f'{name}_{waits}.log').write_text(log)
    if result.returncode or 'ACT_PASS' not in log:raise RuntimeError(name+'\n'+log[-6000:])
    return {'test':str(elf.relative_to(ELFS)),'waits':waits,'elf_sha256':hashlib.sha256(data).hexdigest(),
            'result':next(line for line in log.splitlines() if line.startswith('ACT_PASS'))}


def main():
    global OUT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile',choices=['arch','arch_gate','arch_rvfi'],default='arch')
    args=parser.parse_args()
    OUT=ROOT/'build/rv32_core'/args.profile
    build=validate(args.profile)
    sources=sorted((ROOT/'ip/rv32_core/rtl').glob('*.sv'))
    initial={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    jobs=[(p,waits) for p in sorted(ELFS.rglob('*.elf')) for waits in [0,1]]
    assert len(jobs)==160, f'unexpected test selection: {len(jobs)}'
    rows=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for row in pool.map(execute,jobs):rows.append(row);print(row['result'],flush=True)
    assert initial=={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    assert validate(args.profile)==build
    result={'simulation_profile':args.profile,'build':build,'sources':initial,'sail_version':'0.16','act_revision':subprocess.check_output(
        ['git','rev-parse','HEAD'],cwd=ROOT/'build/tools-src/riscv-arch-test',text=True).strip(),'tests':rows}
    (OUT/'results.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':main()
