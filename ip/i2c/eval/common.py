"""Shared immutable source selection for I2C verification and CX55 evaluation."""
import hashlib
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
IP = ROOT / 'ip/i2c'
sys.path.insert(0, str(ROOT / 'tools'))
from project_env import formal_bin, std_lib_dir, tool


def sources(variant):
    if variant == 'original':
        return [IP/'vendor/common/register.sv', IP/'vendor/rtl/i2c_master_bit_ctrl.sv',
                IP/'vendor/rtl/i2c_master_byte_ctrl.sv', IP/'vendor/rtl/apb4_i2c.sv']
    return [IP/'rtl/ecos_i2c_bit.sv', IP/'rtl/ecos_i2c_byte.sv', IP/'rtl/ecos_i2c.sv']


def top(variant):
    return 'apb4_i2c' if variant == 'original' else 'ecos_i2c'


def flags(variant):
    return (['-D__VERILOG__', '-DSV_ASSRT_DISABLE', '-I'+str(IP/'vendor/common'),
             '-I'+str(IP/'vendor/rtl')] if variant == 'original' else ['-I'+str(IP/'rtl')])


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def snapshot(variant):
    paths=sources(variant)+list((IP/('vendor' if variant=='original' else 'rtl')).rglob('*.svh'))
    return {str(p.relative_to(ROOT)): sha(p) for p in paths}


def run(command, log, timeout=300):
    p=subprocess.run(list(map(str, command)),cwd=ROOT,capture_output=True,text=True,timeout=timeout)
    text=p.stdout+p.stderr
    Path(log).write_text(text)
    if p.returncode:
        raise RuntimeError(f'{log}: exit {p.returncode}\n{text[-2500:]}')
    return text
