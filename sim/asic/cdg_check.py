#!/usr/bin/env python3
"""Four-state CDG/vendor/N55 comparison with two required negative controls."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "build/cdg_io"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    iv = os.environ.get("IVERILOG") or shutil.which("iverilog")
    vvp = os.environ.get("VVP") or shutil.which("vvp")
    if not iv or not vvp:
        raise SystemExit("Set IVERILOG and VVP or add Icarus to PATH")
    adapter_path = ROOT / "sim/asic/cdg_functional.v"
    original = adapter_path.read_text().replace("module PDBSDU (", "module PDBSDU_adapter (")
    variants = {"positive": original,
                "oe_inverted": original.replace("(PAD, A, OE)", "(PAD, A, ~OE)"),
                "receiver_disabled": original.replace("and (C, PAD, IE)", "and (C, PAD, 1'b0)")}
    sources = [ROOT / "lib/vendor/IC055L_GPIO3P3V_CDG.v", ROOT / "lib/vendor/icsIOA_N55_3P3.v",
               ROOT / "sim/asic/cdg_pad_tb.sv"]
    sources.extend([ROOT / "rtl/i2c_pad.sv", ROOT / "rtl/gpio_pad.sv"])
    results = []
    for name, text in variants.items():
        if name != "positive" and text == original:
            raise AssertionError("negative control not applied")
        model = OUT / f"{name}.v"
        model.write_text(text)
        executable = OUT / f"{name}.vvp"
        commands = [[iv, "-g2012", "-DPDK_CX55_CDG", "-DCDG_WITH_I2C", "-DCDG_WITH_GPIO", "-s", "cdg_pad_tb", "-o", str(executable), *map(str, sources), str(model)],
                    [vvp, str(executable), "+bus_conflict_off"]]
        build = subprocess.run(commands[0], text=True, capture_output=True)
        (OUT / f"{name}.build.log").write_text(build.stdout + build.stderr)
        if build.returncode:
            raise RuntimeError(f"Icarus compile failed: {name}")
        run = subprocess.run(commands[1], text=True, capture_output=True)
        (OUT / f"{name}.log").write_text(run.stdout + run.stderr)
        passed = run.returncode == 0 and "CDG_PAD_PASS cases=528" in run.stdout
        if passed != (name == "positive") or (name != "positive" and "FATAL" not in run.stdout):
            raise AssertionError(f"unexpected test outcome: {name}; see {OUT}")
        results.append({"case": name, "exit_code": run.returncode, "commands": commands,
                        "expected_failure_detected": name != "positive"})
    files = [*sources, adapter_path, Path(__file__).resolve()]
    result = {"result": "PASS", "four_state_cases": 528, "negative_controls": 2,
              "scope": "digital behavior; configured pulls-off/8mA; analog/ESD not modeled",
              "inputs": {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files},
              "iverilog_version": subprocess.check_output([iv, "-V"], stderr=subprocess.STDOUT, text=True),
              "runs": results}
    (OUT / "results.json").write_text(json.dumps(result, indent=2) + "\n")
    print("CDG_IO_ACCEPTANCE_PASS 528 four-state cases; 2 negative controls")


if __name__ == "__main__":
    main()
