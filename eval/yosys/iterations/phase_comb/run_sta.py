#!/usr/bin/env python3
"""Run OpenSTA on the CX55-mapped old_ip SPI controller netlists."""

from __future__ import annotations

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[4] / "tools"))
from project_env import std_lib


import argparse
import json
from pathlib import Path
import re
import subprocess
import sys


HERE = Path(__file__).resolve().parent
EVAL = HERE.parent
ROOT = EVAL.parents[1]
YOSYS_OUT = EVAL / "out"
OUT = YOSYS_OUT / "opensta"
DEFAULT_LIBERTY = Path(
    str(std_lib())
)

FREQUENCIES_MHZ = (25.0, 33.3333333333, 40.0, 50.0)
VARIANTS = ("baseline_128", "candidate_64", "fast_read")
IO_MODELS = ("n25q_model", "ecos_soc_sdc")
MARKERS = (
    "REG_SETUP",
    "REG_HOLD",
    "MISO_SETUP",
    "MISO_HOLD",
    "SPI_OUTPUT_SETUP",
    "SPI_OUTPUT_HOLD",
    "DESIGN_RULES",
)


def label_frequency(freq: float) -> str:
    return (f"{freq:g}").replace(".", "p")


def netlist_for(freq: float, variant: str) -> Path:
    if variant.startswith("fast_read"):
        suffix = variant.removeprefix("fast_read").lstrip("_")
        return YOSYS_OUT / ("fast_read" + ("_" + suffix if suffix else "")) / "mapped_netlist.v"
    # Existing Yosys maps are at 25 MHz and 50 MHz SCK. For intermediate
    # points, use the 50 MHz map and only change the OpenSTA clock period.
    map_case = "sck25_pclk50" if freq == 25.0 else "sck50_pclk100"
    return YOSYS_OUT / map_case / variant / "mapped_netlist.v"


def tcl_quote(path: Path) -> str:
    value = str(path.resolve())
    if "}" in value:
        raise ValueError(f"unsupported brace in path: {value}")
    return "{" + value + "}"


def constraints_for(io_model: str, sck_mhz: float) -> list[str]:
    if io_model == "n25q_model":
        # N25Q128 VG12 model parameters: tCLQV=5 ns, tCLQX=1 ns,
        # tDVCH=1.75 ns and tCHDX=3 ns.
        miso_max, miso_min = 5.0, 1.0
        mosi_max, mosi_min = 1.75, -3.0
    elif io_model == "ecos_soc_sdc":
        # Match the old SPI IO budgets in ECOS_SoC2609/asic_top_sta.tcl:
        # input max = 0.35*T_SCK + 1.1 ns, input min = -0.1 ns,
        # output max/min = +5.1/-5.1 ns.
        sck_period_ns = 1000.0 / sck_mhz
        miso_max, miso_min = sck_period_ns * 0.35 + 1.1, -0.1
        mosi_max, mosi_min = 5.1, -5.1
    else:
        raise ValueError(io_model)

    return [
        "# APB setup/hold and bus outputs are bounded with a small local budget.",
        "set_input_delay -max 0.5 -clock PCLK [get_ports {paddr* psel penable pwrite pwdata* pwstrb*}]",
        "set_input_delay -min 0.0 -clock PCLK [get_ports {paddr* psel penable pwrite pwdata* pwstrb*}]",
        "set_output_delay -max 0.5 -clock PCLK [get_ports {pready prdata* pslverr spi_irq_out}]",
        "set_output_delay -min 0.0 -clock PCLK [get_ports {pready prdata* pslverr spi_irq_out}]",
        "set_false_path -from [get_ports presetn]",
        f"set_input_delay -max {miso_max:.6f} -clock SCK -clock_fall [get_ports spi_miso]",
        f"set_input_delay -min {miso_min:.6f} -clock SCK -clock_fall [get_ports spi_miso]",
        f"set_output_delay -max {mosi_max:.6f} -clock SCK [get_ports {{spi_mosi spi_cs*}}]",
        f"set_output_delay -min {mosi_min:.6f} -clock SCK [get_ports {{spi_mosi spi_cs*}}]",
        # Match the existing full-chip old-SPI hold exception: MOSI/CS are
        # launched by PCLK on the opposite SCK phase from the flash sample.
        "set_multicycle_path -hold 1 -start -from [get_clocks PCLK] -to [get_ports {spi_mosi spi_cs*}]",
        "set_input_transition 0.10 [get_ports {paddr* psel penable pwrite pwdata* pwstrb* spi_miso}]",
        "set_load 0.05 [get_ports {spi_clk spi_mosi spi_cs*}]",
        "set_load 0.05 [get_ports {pready prdata* pslverr spi_irq_out}]",
    ]


def make_tcl(netlist: Path, liberty: Path, freq: float, io_model: str) -> str:
    pclk_period_ns = 1000.0 / (2.0 * freq)
    if netlist.parent.name.startswith("fast_read"):
        sck_clock = "create_generated_clock -name SCK -source [get_ports pclk] -edges {2 4 6} [get_ports spi_clk]"
    else:
        sck_clock = "create_generated_clock -name SCK -source [get_ports pclk] -divide_by 2 [get_ports spi_clk]"
    lines = [
        f"read_liberty {tcl_quote(liberty)}",
        f"read_verilog {tcl_quote(netlist)}",
        "link_design spi_flash",
        f"create_clock -name PCLK -period {pclk_period_ns:.9f} [get_ports pclk]",
        sck_clock,
        *constraints_for(io_model, freq),
    ]
    for marker, command in (
        ("REG_SETUP", "report_checks -from [all_registers -cells] -to [all_registers -cells] -path_delay max -group_count 1 -digits 3"),
        ("REG_HOLD", "report_checks -from [all_registers -cells] -to [all_registers -cells] -path_delay min -group_count 1 -digits 3"),
        ("MISO_SETUP", "report_checks -from [get_ports spi_miso] -to [all_registers -cells] -path_delay max -group_count 1 -digits 3"),
        ("MISO_HOLD", "report_checks -from [get_ports spi_miso] -to [all_registers -cells] -path_delay min -group_count 1 -digits 3"),
        ("SPI_OUTPUT_SETUP", "report_checks -from [all_registers -cells] -to [get_ports {spi_mosi spi_cs*}] -path_delay max -group_count 1 -digits 3"),
        ("SPI_OUTPUT_HOLD", "report_checks -from [all_registers -cells] -to [get_ports {spi_mosi spi_cs*}] -path_delay min -group_count 1 -digits 3"),
        ("DESIGN_RULES", "report_check_types -all_violators"),
    ):
        lines.extend((f'puts "### {marker}"', command))
    lines.append("exit")
    return "\n".join(lines) + "\n"


def parse_report(log: str, marker: str) -> dict[str, object]:
    start = log.find(f"### {marker}")
    if start < 0:
        return {"slack_ns": None, "startpoint": None, "endpoint": None}
    start = log.find("\n", start) + 1
    later = [log.find(f"### {name}", start) for name in MARKERS if name != marker]
    later = [position for position in later if position >= 0]
    end = min(later) if later else len(log)
    block = log[start:end]
    point = re.search(r"Startpoint:\s*(.+)", block)
    endpoint = re.search(r"Endpoint:\s*(.+)", block)
    slack = re.search(r"([+-]?\d+(?:\.\d+)?)\s+slack \((?:MET|VIOLATED)\)", block)
    return {
        "slack_ns": float(slack.group(1)) if slack else None,
        "startpoint": point.group(1).strip() if point else None,
        "endpoint": endpoint.group(1).strip() if endpoint else None,
    }


def run_one(sta: str, liberty: Path, freq: float, variant: str,
            io_model: str, out: Path) -> dict[str, object]:
    netlist = netlist_for(freq, variant)
    if not netlist.is_file():
        raise FileNotFoundError(netlist)
    out.mkdir(parents=True, exist_ok=True)
    script = out / "run.tcl"
    log_path = out / "sta.log"
    script.write_text(make_tcl(netlist, liberty, freq, io_model))
    result = subprocess.run(
        [sta, "-exit", str(script)], cwd=ROOT, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120,
    )
    log_path.write_text(result.stdout)
    if result.returncode or "Error:" in result.stdout:
        tail = "\n".join(result.stdout.splitlines()[-30:])
        raise RuntimeError(f"OpenSTA failed for {freq:g} MHz {variant} {io_model}:\n{tail}")
    metrics = {name.lower() + "_slack_ns": parse_report(result.stdout, name)["slack_ns"]
               for name in MARKERS[:-1]}
    rules_start = result.stdout.find("### DESIGN_RULES")
    rules_text = result.stdout[rules_start:] if rules_start >= 0 else ""
    max_transition = rules_text.split("max_transition", 1)
    metrics["max_transition_violations"] = (
        len(re.findall(r"\(VIOLATED\)", max_transition[1]))
        if len(max_transition) == 2 else 0
    )
    metrics["frequency_sck_mhz"] = freq
    metrics["frequency_pclk_mhz"] = 2.0 * freq
    metrics["variant"] = variant
    metrics["io_model"] = io_model
    metrics["netlist"] = str(netlist.relative_to(ROOT))
    metrics["critical_paths"] = {
        name.lower(): parse_report(result.stdout, name)
        for name in MARKERS[:-1]
    }
    (out / "summary.json").write_text(json.dumps(metrics, indent=2) + "\n")
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sta", default="sta", help="OpenSTA executable")
    parser.add_argument("--liberty", type=Path, default=DEFAULT_LIBERTY)
    parser.add_argument("--out-dir", type=Path, default=OUT)
    parser.add_argument("--frequencies-mhz", default=",".join(map(str, FREQUENCIES_MHZ)))
    parser.add_argument("--variants", default="baseline_128,candidate_64")
    parser.add_argument("--io-models", default=",".join(IO_MODELS))
    args = parser.parse_args()

    if not args.liberty.is_file():
        raise FileNotFoundError(args.liberty)
    frequencies = [float(item) for item in args.frequencies_mhz.split(",")]
    variants = args.variants.split(",")
    io_models = args.io_models.split(",")
    args.out_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    for freq in frequencies:
        for variant in variants:
            for io_model in io_models:
                label = f"sck{label_frequency(freq)}_{variant}_{io_model}"
                rows.append(run_one(
                    args.sta, args.liberty.resolve(), freq, variant,
                    io_model, args.out_dir / label,
                ))
                print(f"STA {freq:g} MHz {variant} {io_model}: done", flush=True)

    (args.out_dir / "summary.json").write_text(json.dumps(rows, indent=2) + "\n")
    print(args.out_dir / "summary.json")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        raise SystemExit(1)
