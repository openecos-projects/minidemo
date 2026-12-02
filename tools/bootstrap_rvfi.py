#!/usr/bin/env python3
"""Fetch the pinned riscv-formal reference without modifying an existing tree."""
from pathlib import Path
import subprocess,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'ip/rv32_core/rvfi'))
from generate import FORMAL,REVISION


def main():
    if not (FORMAL/'.git').exists():
        assert not FORMAL.exists(),'destination exists without Git metadata'
        FORMAL.parent.mkdir(parents=True,exist_ok=True)
        subprocess.run(['git','clone','https://github.com/YosysHQ/riscv-formal.git',str(FORMAL)],check=True)
        subprocess.run(['git','checkout','--detach',REVISION],cwd=FORMAL,check=True)
    assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=FORMAL,text=True).strip()==REVISION,'wrong riscv-formal revision'
    assert not subprocess.check_output(['git','status','--porcelain'],cwd=FORMAL,text=True).strip(),'reference checkout modified'
    print('RISCV_FORMAL_PIN_PASS',REVISION)


if __name__=='__main__':main()
