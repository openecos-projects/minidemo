#!/usr/bin/env python3
"""Reproducible synthesis comparison for minidemo's ECOS_SoC1 old_ip SPI."""

from __future__ import annotations

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[2] / "tools"))
from project_env import std_lib


import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys


EVAL_DIR = Path(__file__).resolve().parent
ROOT = EVAL_DIR.parents[1]
OUT = EVAL_DIR / "out"
SPI_SRC = ROOT / "rtl/vendor/old_ip/spi/rtl"
UART_DIR = ROOT / "rtl/vendor/old_ip/uart/rtl"
SOC_DEFINE = ROOT / "rtl/include/soc_define.sv"
CPU = ROOT / "rtl/vendor/ysyx_25010028.v"
TOP = ROOT / "rtl/minidemo.sv"
SIM_MAIN = ROOT / "sim/main.cpp"
SIM_VLT = ROOT / "sim/vendor.vlt"

DEFAULT_LIBERTY = Path(
    str(std_lib())
)


def run(cmd: list[str], *, cwd: Path, log: Path | None = None,
        timeout: int = 1800) -> str:
    result = subprocess.run(
        cmd, cwd=cwd, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, timeout=timeout,
    )
    if log is not None:
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(result.stdout)
    if result.returncode:
        tail = "\n".join(result.stdout.splitlines()[-35:])
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(cmd)}\n{tail}")
    return result.stdout


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def yosys_script(spi_dir: Path, out_dir: Path, liberty: Path | None,
                 abc_period_ps: int) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    include_dirs = [ROOT / "rtl/include", spi_dir]
    include_args = " ".join(f"-I{path}" for path in include_dirs)
    spi_files = ["spi_defines.v", "spi_clgen.v", "spi_shift.v",
                 "spi_top.v", "spi_flash.v"]
    sources = [SOC_DEFINE, *(spi_dir / name for name in spi_files)]
    script = out_dir / "synth.ys"
    lines = [f"read_verilog -sv {include_args} " + " ".join(map(str, sources)),
             "hierarchy -check -top spi_flash",
             "synth -top spi_flash",
             "check -assert",
             "select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*",
             f"tee -o {out_dir / 'generic_stats.json'} stat -json -hierarchy -top spi_flash"]
    if liberty is not None:
        lines.extend([
            "design -stash generic",
            "design -reset",
            f"read_verilog -sv {include_args} " + " ".join(map(str, sources)),
            "hierarchy -check -top spi_flash",
            "synth -top spi_flash -noabc",
            f"dfflibmap -liberty {liberty}",
            f"abc -liberty {liberty} -D {abc_period_ps}",
            "clean",
            f"read_liberty -lib -ignore_miss_func {liberty}",
            "check -assert",
            "select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*",
            f"tee -o {out_dir / 'mapped_stats.json'} stat -json -liberty {liberty} -hierarchy -top spi_flash",
            f"write_verilog -noattr {out_dir / 'mapped_netlist.v'}",
        ])
    else:
        lines.append(f"write_verilog -noattr {out_dir / 'generic_netlist.v'}")
    script.write_text("\n".join(lines) + "\n")
    return script


def run_yosys(yosys: str, name: str, spi_dir: Path,
              liberty: Path | None, abc_period_ps: int) -> None:
    out_dir = OUT / name
    script = yosys_script(spi_dir, out_dir, liberty, abc_period_ps)
    run([yosys, "-l", str(out_dir / "yosys.log"), "-s", str(script)],
        cwd=ROOT, log=out_dir / "console.log", timeout=3600)


def make_spi64_sources() -> Path:
    target = OUT / "spi64_sources"
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(SPI_SRC, target)
    defines = target / "spi_defines.v"
    source = defines.read_text()
    source = source.replace("`define SPI_MAX_CHAR_128", "//`define SPI_MAX_CHAR_128")
    source = source.replace("//`define SPI_MAX_CHAR_64", "`define SPI_MAX_CHAR_64")
    active = [line for line in source.splitlines() if not line.lstrip().startswith("//")]
    if ("`define SPI_MAX_CHAR_128" in active or
            "`define SPI_MAX_CHAR_64" not in active):
        raise RuntimeError("could not stage the SPI_MAX_CHAR_64 configuration")
    defines.write_text(source)
    return target


def run_candidate_sim(verilator: str, uart_div: int) -> str:
    image = ROOT / "build/hello.bin"
    if not image.exists():
        run(["make", "build/hello.bin"], cwd=ROOT, log=OUT / "firmware_build.log")

    spi_dir = OUT / "spi64_sources"
    obj_dir = OUT / "spi64_obj"
    spi_files = [spi_dir / name for name in
                 ("spi_defines.v", "spi_clgen.v", "spi_shift.v", "spi_top.v", "spi_flash.v")]
    cmd = [verilator, "--cc", "--exe", "--build", "-j", "2",
           "--top-module", "minidemo", "--timescale-override", "1ns/1ps",
           "--no-timing", "--assert", "--trace", "-Wno-fatal",
           f"-I{ROOT / 'rtl/include'}", f"-I{UART_DIR}", f"-I{spi_dir}",
           "-Mdir", str(obj_dir), "-CFLAGS",
           f"-std=c++17 -DUART_CLKS_PER_BIT={uart_div}",
           str(SIM_VLT), str(CPU), str(UART_DIR / "uart_apb.v"), *map(str, spi_files),
           str(TOP), str(SIM_MAIN)]
    run(cmd, cwd=ROOT, log=OUT / "spi64_verilator.log", timeout=1800)
    result = subprocess.run(
        [str(obj_dir / "Vminidemo"), "--flash", str(image)], cwd=ROOT,
        text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120,
    )
    (OUT / "spi64_sim.log").write_text(result.stdout + result.stderr)
    if result.returncode or result.stdout != "hello ecos\n" or "PASS:" not in result.stderr:
        raise RuntimeError("SPI64 functional simulation failed:\n" + result.stdout + result.stderr)
    return result.stdout


def stat_summary(path: Path) -> dict:
    # Yosys tee writes a JSON document after its log prefix; accept either a
    # plain JSON file or the standard banner-prefixed `tee -o` format.
    raw = path.read_text()
    start = raw.find("{")
    if start < 0:
        raise RuntimeError(f"no JSON statistics found in {path}")
    data = json.loads(raw[start:])
    return data


def comparison(generic: dict, mapped: dict | None) -> dict:
    def reduced(before: float, after: float) -> float | None:
        return round((before - after) * 100.0 / before, 2) if before else None

    base_generic = generic["baseline_128"]
    cand_generic = generic["candidate_64"]
    result = {
        "generic_total_cells": {
            "baseline_128": int(base_generic["design"]["num_cells"]["count"]),
            "candidate_64": int(cand_generic["design"]["num_cells"]["count"]),
            "reduction_percent": reduced(
                int(base_generic["design"]["num_cells"]["count"]),
                int(cand_generic["design"]["num_cells"]["count"])),
        },
        "generic_spi_shift_cells": {
            "baseline_128": int(base_generic["modules"]["\\spi_shift"]["num_cells"]["local_count"]),
            "candidate_64": int(cand_generic["modules"]["\\spi_shift"]["num_cells"]["local_count"]),
        },
    }
    result["generic_spi_shift_cells"]["reduction_percent"] = reduced(
        result["generic_spi_shift_cells"]["baseline_128"],
        result["generic_spi_shift_cells"]["candidate_64"])

    if mapped is not None:
        base_mapped = mapped["baseline_128"]
        cand_mapped = mapped["candidate_64"]
        result["mapped_controller_area"] = {
            "baseline_128": float(base_mapped["design"]["num_cells"]["area"]),
            "candidate_64": float(cand_mapped["design"]["num_cells"]["area"]),
        }
        result["mapped_controller_area"]["reduction_percent"] = reduced(
            result["mapped_controller_area"]["baseline_128"],
            result["mapped_controller_area"]["candidate_64"])
        result["mapped_spi_shift_area"] = {
            "baseline_128": float(base_mapped["modules"]["\\spi_shift"]["num_cells"]["local_area"]),
            "candidate_64": float(cand_mapped["modules"]["\\spi_shift"]["num_cells"]["local_area"]),
        }
        result["mapped_spi_shift_area"]["reduction_percent"] = reduced(
            result["mapped_spi_shift_area"]["baseline_128"],
            result["mapped_spi_shift_area"]["candidate_64"])
    return result


def main() -> int:
    global OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--yosys", default="yosys")
    parser.add_argument("--verilator", default="verilator")
    parser.add_argument("--out-dir", type=Path, default=OUT,
                        help="output directory for this synthesis scenario")
    parser.add_argument("--liberty", type=Path,
                        default=DEFAULT_LIBERTY if DEFAULT_LIBERTY.exists() else None)
    parser.add_argument("--no-liberty", action="store_true",
                        help="run generic synthesis only")
    parser.add_argument("--abc-period-ps", type=int,
                        help="ABC mapping target; not a timing signoff constraint")
    parser.add_argument("--sck-target-mhz", type=float,
                        help="evaluate ABC with PCLK=2*SCK (divider=0); mapping target only")
    parser.add_argument("--uart-div", type=int, default=432)
    parser.add_argument("--skip-sim", action="store_true")
    args = parser.parse_args()

    OUT = args.out_dir.resolve()
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True, exist_ok=True)
    if args.sck_target_mhz is not None and args.abc_period_ps is not None:
        raise ValueError("choose either --sck-target-mhz or --abc-period-ps")
    if args.sck_target_mhz is not None:
        if args.sck_target_mhz <= 0:
            raise ValueError("--sck-target-mhz must be positive")
        abc_period_ps = round(500_000 / args.sck_target_mhz)
    else:
        abc_period_ps = args.abc_period_ps or 10000
    if abc_period_ps <= 0:
        raise ValueError("--abc-period-ps must be positive")
    liberty = None if args.no_liberty else args.liberty
    if liberty is not None and not liberty.is_file():
        raise FileNotFoundError(f"Liberty file not found: {liberty}")

    spi64_dir = make_spi64_sources()
    if not args.skip_sim:
        sim_output = run_candidate_sim(args.verilator, args.uart_div)
        if sim_output != "hello ecos\n":
            raise RuntimeError(f"unexpected SPI64 UART output: {sim_output!r}")

    run_yosys(args.yosys, "baseline_128", SPI_SRC, liberty, abc_period_ps)
    run_yosys(args.yosys, "candidate_64", spi64_dir, liberty, abc_period_ps)

    versions = {
        "yosys": run([args.yosys, "-V"], cwd=ROOT).strip(),
        "verilator": run([args.verilator, "--version"], cwd=ROOT).strip(),
    }
    input_files = [SOC_DEFINE, CPU, TOP, UART_DIR / "uart_apb.v", SIM_MAIN,
                   *(SPI_SRC / name for name in
                     ("spi_defines.v", "spi_clgen.v", "spi_shift.v", "spi_top.v", "spi_flash.v"))]
    summary = {
        "scope": "standalone spi_flash controller from ECOS_SoC1/old_ip; candidate also gets full minidemo Verilator UART/Flash regression",
        "configs": {
            "baseline_128": "unaltered rtl/vendor/old_ip/spi/rtl sources",
            "candidate_64": "same SPI RTL, only SPI_MAX_CHAR_128 -> SPI_MAX_CHAR_64 in staged spi_defines.v",
        },
        "simulation": ("PASS: candidate emitted exactly 'hello ecos\\n' from SPI Flash"
                       if not args.skip_sim else "SKIPPED by --skip-sim"),
        "mapping": {
            "liberty": str(liberty) if liberty else None,
            "liberty_sha256": sha256(liberty) if liberty else None,
            "abc_period_ps": abc_period_ps if liberty else None,
            "frequency_scenario": ({
                "target_sck_mhz": args.sck_target_mhz,
                "assumed_pclk_mhz": 2 * args.sck_target_mhz,
                "assumption": "SPI divider=0, SCK=PCLK/2",
                "note": "ABC mapping target only; it does not prove timing closure at this frequency.",
            } if args.sck_target_mhz is not None else None),
            "warning": "ABC target mapping and cell area are comparative estimates; this flow has no IO constraints, placement, CTS, parasitics, or static timing analysis.",
        },
        "versions": versions,
        "input_sha256": {str(p.relative_to(ROOT)): sha256(p) for p in input_files},
        "generic_stats": {
            name: stat_summary(OUT / name / "generic_stats.json")
            for name in ("baseline_128", "candidate_64")
        },
        "mapped_stats": ({
            name: stat_summary(OUT / name / "mapped_stats.json")
            for name in ("baseline_128", "candidate_64")
        } if liberty else None),
    }
    summary["comparison"] = comparison(summary["generic_stats"], summary["mapped_stats"])
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Yosys evaluation complete: {OUT / 'summary.json'}")
    print("Baseline and SPI64 candidate logs/statistics are in eval/yosys/out/")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)
