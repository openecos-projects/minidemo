#!/usr/bin/env python3
"""Build an observational wrapper around the unmodified native core interface."""
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/rv32_core/rvfi'
FORMAL=ROOT/'build/tools-src/riscv-formal'
REVISION='c992aa61fdfe0846c5ed90324c596202a1c69b76'


def generate():
    OUT.mkdir(parents=True,exist_ok=True)
    core=(ROOT/'ip/rv32_core/rtl/rv32_core.sv').read_text()
    header=core[:core.index(');')].replace('module rv32_core','module rv32_checked')
    adapter=(ROOT/'ip/rv32_core/rvfi/rv32_rvfi.sv').read_text()
    outputs=adapter[adapter.index('    output wire rvfi_valid'):adapter.index('\n);')]
    # All native trace and bus ports are retained for the existing scoreboards.
    text=header+',\n'+outputs+'\n);\n'
    text+='    rv32_core #(.RESET_PC(RESET_PC)) u_core(.*);\n'
    text+='    rv32_rvfi rvfi_adapter(.*);\n'
    text+='`ifdef ECOS_RVFI_CHECK\n    rv32_rvfi_check rvfi_checker(.*);\n`endif\nendmodule\n'
    target=OUT/'rv32_checked.sv'
    if not target.exists() or target.read_text()!=text:target.write_text(text)
    (OUT/'include').mkdir(exist_ok=True)
    target=OUT/'include/Vrv32_core.h';text='#include "Vrv32_checked.h"\nusing Vrv32_core=Vrv32_checked;\n'
    if not target.exists() or target.read_text()!=text:target.write_text(text)
    return OUT/'rv32_checked.sv'


if __name__=='__main__':generate()
