
# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[2] / "tools"))
from project_env import std_lib_dir, tool

import hashlib,pathlib
HERE=pathlib.Path(__file__).resolve().parent;ROOT=HERE.parents[1];BUILD=HERE/'build';BUILD.mkdir(exist_ok=True)
LIBDIR=pathlib.Path(str(std_lib_dir()))
TT=LIBDIR/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib';STA=tool('sta', 'OPENSTA')
VARIANTS=['baseline','uart_opt','general']
def sha(p):return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def sources(variant):
 files=[ROOT/'rtl/vendor/ysyx_25010028.v']
 files+=sorted((ROOT/'ip/spi_flash/rtl').glob('*.sv')) if variant=='general' else [ROOT/'rtl/spi_fast/spi_flash.v']
 if variant=='baseline':files.append(ROOT/'rtl/vendor/old_ip/uart/rtl/uart_apb.v')
 else:files.extend(p for p in sorted((ROOT/'ip/uart/rtl').glob('*.v')) if p.name!='uart_defines.v')
 files.append(HERE/'rtl'/('minidemo_general.sv' if variant=='general' else 'minidemo.sv'));return files
def includes(variant):return [ROOT/'rtl/include',ROOT/('rtl/vendor/old_ip/uart/rtl' if variant=='baseline' else 'ip/uart/rtl')]
def defines(variant):return [] if variant=='baseline' else ['OPTIMIZED_UART']
def source_hashes(variant):
 files=sources(variant)+[HERE/'common.py']
 files+=list((ROOT/('rtl/vendor/old_ip/uart/rtl/uart16550' if variant=='baseline' else 'ip/uart/rtl')).glob('*.v'))
 files.append(ROOT/'rtl/include/soc_define.sv');return {str(p):sha(p) for p in files}
