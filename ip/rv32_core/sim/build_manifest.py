#!/usr/bin/env python3
"""Bind compiled reference/RTL sources to the binary used by the regression."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/rv32_core'


def hashes(profile='core'):
    sources=sorted((ROOT/'ip/rv32_core/rtl').glob('*.sv'))
    extra=['Makefile','sim/build_manifest.py']
    extra += ['sim/core_test.cpp','sim/reference.hpp','sim/run.py'] if profile.startswith('core') else ['sim/arch_test.cpp','sim/run_arch.py']
    sources += [ROOT/'ip/rv32_core'/n for n in extra]
    if profile in ['arch_gate','core_gate']:
        sources += [ROOT/'ip/rv32_core/sim/gate_arch.py',OUT/'arch_gate/core.v',OUT/'arch_gate/cells.v']
    if profile=='core_gate':sources += [ROOT/'ip/rv32_core/sim/gate_core.py']
    if profile.endswith('_rvfi'):
        sources += [ROOT/'ip/rv32_core/rvfi'/n for n in ['rv32_rvfi.sv','rv32_rvfi_check.sv','generate.py','run.py','vendor.vlt','models.py']]
        sources += [OUT/'rvfi/rv32_checked.sv',OUT/'rvfi/include/Vrv32_core.h']
        models=OUT/'rvfi/models'
        sources += [models/'isa_rv32imc.v',models/'isa_rv32imc.txt',models/'manifest.json']
        sources += [models/f'insn_{n}.v' for n in (models/'isa_rv32imc.txt').read_text().split()]
    return {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}


def validate(profile='core'):
    data=json.loads((OUT/f'{profile}_build_manifest.json').read_text())
    assert data['sources']==hashes(profile), 'sources differ from compiled core'
    binary=OUT/profile/'Vrv32_core'
    assert data['binary_sha256']==hashlib.sha256(binary.read_bytes()).hexdigest(), 'core binary changed'
    return data


if __name__=='__main__':
    profile=sys.argv[2] if len(sys.argv)>2 else 'core'
    assert profile in ['core','arch','arch_gate','core_gate','core_rvfi','arch_rvfi']
    if sys.argv[1]=='capture':
        (OUT/f'{profile}_build_pending.json').write_text(json.dumps(hashes(profile),indent=2)+'\n')
    else:
        expected=json.loads((OUT/f'{profile}_build_pending.json').read_text())
        assert expected==hashes(profile), 'sources changed during compile'
        data={'sources':expected,'binary_sha256':hashlib.sha256((OUT/profile/'Vrv32_core').read_bytes()).hexdigest(),
              'spike_revision':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT/'build/tools-src/spike',text=True).strip(),
              'verilator':subprocess.check_output(['verilator','--version'],text=True).strip()}
        (OUT/f'{profile}_build_manifest.json').write_text(json.dumps(data,indent=2)+'\n')
