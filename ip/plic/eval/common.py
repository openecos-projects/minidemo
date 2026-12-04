"""Shared immutable source selection for PLIC verification and CX55 evaluation."""
import hashlib
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
IP = ROOT / 'ip/plic'
sys.path.insert(0, str(ROOT / 'tools'))
from project_env import formal_bin, std_lib_dir, tool


def sources(variant):
    if variant=='legacy':return [IP/'vendor/common/register.sv',IP/'vendor/common/edge_det.sv',*[IP/'vendor/rtl'/n for n in ['apb4_plic.sv','plic_core.sv','plic_gateway.sv','prio_tree.sv']],IP/'eval/legacy_top.sv']
    return [IP/'rtl/ecos_plic.sv']
def top(variant):return 'ecos_plic'
def flags(variant):return ['-D__VERILOG__','-DSV_ASSRT_DISABLE','-I'+str(IP/'vendor/common'),'-I'+str(IP/'vendor/rtl')] if variant=='legacy' else []

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def snapshot(variant):
    paths=sources(variant)+(list((IP/'vendor').rglob('*.svh')) if variant=='legacy' else [])
    return {str(p.relative_to(ROOT)): sha(p) for p in paths}


def run(command, log, timeout=300):
    p=subprocess.run(list(map(str, command)),cwd=ROOT,capture_output=True,text=True,timeout=timeout)
    text=p.stdout+p.stderr
    Path(log).write_text(text)
    if p.returncode:
        raise RuntimeError(f'{log}: exit {p.returncode}\n{text[-2500:]}')
    return text
