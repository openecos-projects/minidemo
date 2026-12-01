#!/usr/bin/env python3
"""Bind compiled reference/RTL sources to the binary used by the regression."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/rv32_core'


def hashes():
    sources=sorted((ROOT/'ip/rv32_core/rtl').glob('*.sv'))
    sources += [ROOT/'ip/rv32_core'/n for n in ['Makefile','sim/core_test.cpp','sim/reference.hpp']]
    return {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}


def validate():
    data=json.loads((OUT/'core_build_manifest.json').read_text())
    assert data['sources']==hashes(), 'sources differ from compiled core'
    binary=OUT/'core/Vrv32_core'
    assert data['binary_sha256']==hashlib.sha256(binary.read_bytes()).hexdigest(), 'core binary changed'
    return data


if __name__=='__main__':
    if sys.argv[1]=='capture':
        (OUT/'core_build_pending.json').write_text(json.dumps(hashes(),indent=2)+'\n')
    else:
        expected=json.loads((OUT/'core_build_pending.json').read_text())
        assert expected==hashes(), 'sources changed during compile'
        data={'sources':expected,'binary_sha256':hashlib.sha256((OUT/'core/Vrv32_core').read_bytes()).hexdigest(),
              'spike_revision':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT/'build/tools-src/spike',text=True).strip(),
              'verilator':subprocess.check_output(['verilator','--version'],text=True).strip()}
        (OUT/'core_build_manifest.json').write_text(json.dumps(data,indent=2)+'\n')
