#!/usr/bin/env python3
"""Synthesize the standalone fast-read SPI controller with the CX55 library."""

from __future__ import annotations

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import std_lib


import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
EVAL = HERE.parent
ROOT = EVAL.parents[1]
OUT = EVAL / "out/fast_read"
RTL = ROOT / "rtl/spi_fast/spi_flash.v"
DEFINE = ROOT / "rtl/include/soc_define.sv"
DEFAULT_LIBERTY = Path(
    str(std_lib())
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yosys", default="yosys")
    parser.add_argument("--liberty", type=Path, default=DEFAULT_LIBERTY)
    parser.add_argument("--out-dir", type=Path, default=OUT)
    parser.add_argument("--sck-target-mhz", type=float, default=50.0,
                        help="ABC maps against PCLK=2*SCK; not a timing signoff")
    parser.add_argument("--buffer-load-ff", type=float, default=15.0,
                        help="ABC output load, in fF; 0 reproduces unbuffered mapping")
    args = parser.parse_args()
    if not args.liberty.is_file():
        raise FileNotFoundError(args.liberty)
    if args.sck_target_mhz <= 0:
        raise ValueError("--sck-target-mhz must be positive")

    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    abc_period_ps = round(500_000 / args.sck_target_mhz)
    script = out / "synth.ys"
    abc_constr = out / "abc.constr"
    abc_constr.write_text(f"set_driving_cell BUFX2H7R\nset_load {args.buffer_load_ff}\n")
    constr = f"-constr {abc_constr}" if args.buffer_load_ff else ""
    commands = [
        f"read_verilog -sv -I{ROOT / 'rtl/include'} {DEFINE} {RTL}",
        "hierarchy -check -top spi_flash",
        "synth -top spi_flash -noabc",
        "check -assert",
        "select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*",
        f"dfflibmap -liberty {args.liberty}",
        f"abc -liberty {args.liberty} -D {abc_period_ps} {constr}",
        "clean",
        f"read_liberty -lib -ignore_miss_func {args.liberty}",
        "check -assert",
        "select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*",
        f"tee -o {out / 'mapped_stats.json'} stat -json -liberty {args.liberty} -top spi_flash",
        f"write_verilog -noattr {out / 'mapped_netlist.v'}",
        f"write_json {out / 'mapped_netlist.json'}",
    ]
    script.write_text("\n".join(commands) + "\n")
    result = subprocess.run(
        [args.yosys, "-l", str(out / "yosys.log"), "-s", str(script)],
        cwd=ROOT, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, timeout=3600,
    )
    (out / "console.log").write_text(result.stdout)
    if result.returncode:
        print("\n".join(result.stdout.splitlines()[-40:]), file=sys.stderr)
        return result.returncode
    (out / "source_spi_flash.v").write_bytes(RTL.read_bytes())
    manifest = {
        "rtl": str(RTL), "rtl_sha256": hashlib.sha256(RTL.read_bytes()).hexdigest(),
        "liberty": str(args.liberty), "sck_target_mhz": args.sck_target_mhz,
        "abc_load_ff": args.buffer_load_ff, "abc_period_ps": abc_period_ps,
        "note": "Synthesized cell area; excludes pads, CTS and wire parasitics.",
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Mapped fast-read SPI controller: {out / 'mapped_netlist.v'}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1)
