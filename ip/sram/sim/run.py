#!/usr/bin/env python3
"""Four-state, independent-scoreboard regression against original SRAM models."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import tool

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "build/sram_test"
IVERILOG = os.environ.get("IVERILOG", tool('iverilog', 'IVERILOG'))
VVP = os.environ.get("VVP", tool('vvp', 'VVP'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--words', nargs='+', type=int, choices=(512, 1024, 2048), default=[512])
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for words in args.words:
        mux = 8 if words == 2048 else 4
        name = f"ics55_ecos_sram_{words}x32_m{mux}_vt2_ports"
        model = ROOT / "build/memory" / name / (name + ".v")
        if not model.exists():
            model = ROOT / 'lib/sram' / name / (name + '.v')
        if not model.is_file():
            parser.error(f'{words}-word macro model is missing; run tools/memory_compiler.py first')
        exe = OUT / f"sram_{words}.vvp"
        files = [ROOT / "ip/sram/rtl/cx55_sram.sv", ROOT / "ip/sram/sim/cx55_sram_model.sv",
                 ROOT / "ip/sram/sim/tb_sram.sv", model]
        cmd = [IVERILOG]
        if os.environ.get("IVERILOG_BASE"):
            cmd += ["-B", os.environ["IVERILOG_BASE"]]
        cmd += ["-g2012", "-DTX_TIMING_UNIT", "-s", "tb_sram",
                f"-Ptb_sram.BANK_WORDS={words}", "-o", str(exe), *map(str, files)]
        compiled = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        (OUT / f"compile_{words}.log").write_text(compiled.stdout + compiled.stderr)
        compiled.check_returncode()
        run = subprocess.run([VVP, str(exe)], cwd=ROOT, capture_output=True, text=True, timeout=120)
        log = run.stdout + run.stderr
        (OUT / f"test_{words}.log").write_text(log)
        run.check_returncode()
        if "SRAM_PASS" not in log or "Error_Message" in log or "Warning_Message" in log:
            raise RuntimeError(log[-3000:])
        row = {"bank_words": words, "pass": True,
               "sources": {str(f.relative_to(ROOT)): hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
               "result": next(line for line in log.splitlines() if "SRAM_PASS" in line)}
        rows.append(row)
        print(row["result"], flush=True)
    (OUT / "results.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    main()
