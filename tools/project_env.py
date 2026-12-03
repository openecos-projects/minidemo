"""Portable tool/PDK locations; machine settings belong in the caller's environment."""
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]

def tool(name, variable=None):
    """Resolve an explicit executable override, then PATH, then the command name."""
    return os.environ.get(variable or name.upper()) or shutil.which(name) or name

def cross_prefix():
    return os.environ.get('CROSS_COMPILE', 'riscv64-unknown-elf-')

def formal_bin():
    override = os.environ.get('OSS_CAD_SUITE_BIN')
    if override:
        return Path(override).expanduser().resolve()
    executable = shutil.which('sby')
    return Path(executable).parent if executable else ROOT / '.local/tools/oss-cad-suite/bin'

def std_lib_dir():
    return Path(os.environ.get('CX55_STD_LIB_DIR', ROOT / '.local/pdk/cx55/std/lib')).expanduser()

def io_lib_dir():
    return Path(os.environ.get('CX55_IO_LIB_DIR', ROOT / '.local/pdk/cx55/io')).expanduser()

def std_lib():
    return Path(os.environ.get('CX55_STD_LIB', std_lib_dir() / 'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib'))

def io_lib():
    return Path(os.environ.get('CX55_IO_LIB', io_lib_dir() / 'ICSIOA_N55_3P3_tt_1p2_3p3_25c.lib'))
