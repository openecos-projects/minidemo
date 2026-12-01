#!/usr/bin/env python3
"""Map complete banked SRAM adapter and evaluate real macro/standard-cell arcs."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import std_lib_dir, tool

import hashlib
import json
from pathlib import Path
import re
import subprocess
from buffer import buffer_macros

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "build/sram_eval"
LIBDIR = Path(str(std_lib_dir()))
STA = tool('sta', 'OPENSTA')
PAIRS = {
    "typ_tt_1p2_25": "tt1p2v25cctyp",
    "ss_cworst_1p08_m40": "ss1p08vm40ccmax",
    "ss_rcworst_1p08_125": "ss1p08v125ccmax",
    "ff_rcbest_1p32_m40": "ff1p32vm40ccmin",
    "ff_cbest_1p32_125": "ff1p32v125ccmin",
}


def run(command, log):
    result = subprocess.run(list(map(str, command)), cwd=ROOT, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=600)
    log.write_text(result.stdout)
    if result.returncode or re.search(r"(^|\n)Error:", result.stdout):
        raise RuntimeError(str(log) + "\n" + result.stdout[-2000:])
    return result.stdout


def datasheet():
    rows = []
    for p in sorted((ROOT / "build/memory").glob("*/*.ds")):
        text = p.read_text()
        words = int(re.search(r"Word\s*:\s*(\d+)", text)[1])
        area = float(re.search(r"Area\s*:\s*([\d.]+)", text)[1])
        timings = {}
        for key in ["trcq", "trc", "twc"]:
            line = re.search(r"\|\s*" + key + r"\s*\|([^\n]+)", text)[1]
            timings[key] = list(map(float, re.findall(r"\d+\.\d+", line)))[:8]
        rows.append({"name": p.stem, "words": words, "area_um2": area,
                     "macro_area_64kib_um2": area * (16384 // words),
                     "datasheet_timings_ns": timings,
                     "worst_datasheet_period_ns": max(timings["trc"] + timings["twc"]),
                     "source_sha256": hashlib.sha256(p.read_bytes()).hexdigest()})
    return rows


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    sheet = datasheet()
    (OUT / "datasheet.json").write_text(json.dumps(sheet, indent=2) + "\n")
    all_rows = []
    for words, mux in [(512, 4), (1024, 4), (2048, 8)]:
        name = f"ics55_ecos_sram_{words}x32_m{mux}_vt2_ports"
        macro = ROOT / "build/memory" / name
        out = OUT / str(words)
        out.mkdir(exist_ok=True)
        stdtt = LIBDIR / "ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib"
        memtt = macro / (name + "_tt1p2v25cctyp.lib")
        (out / "abc.constr").write_text("set_driving_cell BUFX2H7R\nset_load 15\n")
        ys = [f"read_liberty -lib -ignore_miss_func {memtt}",
              "read_verilog -sv ip/sram/rtl/cx55_sram.sv",
              f"chparam -set BANK_WORDS {words} cx55_sram",
              "hierarchy -check -top cx55_sram", "synth -top cx55_sram -flatten -noabc",
              "check -assert", "select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*",
              f"dfflibmap -liberty {stdtt}",
              f"abc -liberty {stdtt} -D 4000 -constr {out/'abc.constr'}", "clean",
              f"read_liberty -lib -ignore_miss_func {stdtt}", "check -assert",
              f"write_verilog -noattr -simple-lhs {out/'netlist.v'}", f"write_json {out/'netlist.json'}",
              f"tee -o {out/'stats.json'} stat -json -liberty {stdtt} -liberty {memtt}"]
        script = out / "synth.ys"
        script.write_text("\n".join(ys) + "\n")
        run(["yosys", "-Q", "-T", "-s", script], out / "synth.log")
        original=json.loads((out / 'netlist.json').read_text())
        buffered,audit=buffer_macros(original,name)
        (out/'raw.v').write_bytes((out/'netlist.v').read_bytes())
        (out/'buffered.json').write_text(json.dumps(buffered))
        (out/'buffer_audit.json').write_text(json.dumps(audit,indent=2)+'\n')
        # Validate buffer truth functions in the actual mapping library.
        libtext=stdtt.read_text()
        for kind in ['BUFX0P5H7R','BUFX2H7R','BUFX3H7R']:
            celltext=libtext.split('cell ('+kind+')',1)[1].split('\n  cell (',1)[0]
            if not re.search(r'function\s*:\s*"A"',celltext):
                raise RuntimeError('Unexpected buffer function: '+kind)
        for change in audit['resized']:
            def functions(kind):
                block=libtext.split('cell ('+kind+')',1)[1].split('\n  cell (',1)[0]
                return re.findall(r'function\s*:\s*"([^"]+)"',block)
            if not functions(change['from']) or functions(change['from'])!=functions(change['to']):
                raise RuntimeError('Resize function mismatch')
        (out/'buffer.ys').write_text('\n'.join([
            f'read_json {out/"buffered.json"}', 'hierarchy -check -top cx55_sram', 'check -assert',
            f'write_verilog -noattr -simple-lhs {out/"netlist.v"}',
            f'tee -o {out/"buffered_stats.json"} stat -json -liberty {stdtt} -liberty {memtt}'])+'\n')
        run(['yosys','-Q','-T','-s',out/'buffer.ys'],out/'buffer.log')
        net = json.loads((out / "netlist.json").read_text())["modules"]["cx55_sram"]
        count = sum(c["type"] == name for c in net["cells"].values())
        if count != 8192 // words:
            raise RuntimeError(f"Macro count mismatch: {count}")
        for corner, memcorner in PAIRS.items():
            std = LIBDIR / f"ics55_LLSC_H7CR_{corner}_nldm.lib"
            if not std.exists():
                raise FileNotFoundError(std)
            mem = macro / f"{name}_{memcorner}.lib"
            for period in [4.0, 5.0, 6.0, 10.0]:
                tag = f"{corner}_{period:g}"
                tcl = out / (tag + ".tcl")
                lines = [f"read_liberty {{{std}}}", f"read_liberty {{{mem}}}",
                         f"read_verilog {{{out/'netlist.v'}}}", "link_design cx55_sram",
                         f"create_clock -name SYS -period {period} [get_ports clk]",
                         "set_clock_transition 0.05 [get_clocks SYS]",
                         "set_clock_uncertainty -setup 0.10 [get_clocks SYS]",
                         "set_clock_uncertainty -hold 0.05 [get_clocks SYS]",
                         "set ins [get_ports {reset req_valid req_addr* req_write req_wdata* req_wstrb* rsp_ready}]",
                         "set_driving_cell -lib_cell BUFX2H7R $ins",
                         "set_input_delay -clock SYS -max 0.50 $ins",
                         "set_input_delay -clock SYS -min 0.10 $ins",
                         "set_output_delay -clock SYS -max 0.50 [all_outputs]",
                         "set_output_delay -clock SYS -min 0.10 [all_outputs]",
                         "set_load 0.015 [all_outputs]",
                         # These are hard-wired macro margin controls in RTL.
                         "set_case_analysis 0 [get_pins -hierarchical */MARE]",
                         "set_case_analysis 0 [get_pins -hierarchical {*/MAR[0] */MAR[1] */MAR[2]}]",
                         "set_case_analysis 1 [get_pins -hierarchical {*/MAR[3]}]",
                         'puts "CHECK_SETUP"', "check_setup -verbose",
                         'puts "SETUP"', "report_checks -path_delay max -group_count 5 -digits 4",
                         'puts "HOLD"', "report_checks -path_delay min -group_count 5 -digits 4",
                         'puts "PERIOD"', "report_check_types -min_period -verbose -digits 4",
                         'puts "RULES"', "report_check_types -all_violators -digits 4",
                         'puts "UNCONSTRAINED"', "report_checks -unconstrained -group_count 3", "exit"]
                tcl.write_text("\n".join(lines) + "\n")
                log = run([STA, "-exit", tcl], out / (tag + ".log"))
                row = {"bank_words": words, "macro_count_32kib": count,
                       "corner": corner, "period_ns": period}
                for key, end in [("SETUP", "HOLD"), ("HOLD", "PERIOD")]:
                    block = log.split(key + "\n")[-1].split(end + "\n")[0]
                    slacks = [float(s) for s in re.findall(r"(-?\d+\.\d+)\s+slack \(", block)]
                    if not slacks:
                        raise RuntimeError("Missing paths: " + str(tcl))
                    row[key.lower() + "_ns"] = min(slacks)
                row["rule_violations"] = log.split("RULES\n")[-1].split("UNCONSTRAINED\n")[0].count("(VIOLATED)")
                row["warnings"] = [l for l in log.splitlines() if "Warning:" in l]
                all_rows.append(row)
        print("SRAM_STA", words, "completed", flush=True)
    (OUT / "results.json").write_text(json.dumps(all_rows, indent=2) + "\n")


if __name__ == "__main__":
    main()
