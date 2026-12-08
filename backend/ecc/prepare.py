#!/usr/bin/env python3
"""Prepare an immutable, source-bound ECC core project; never run legacy tools."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tomllib

ROOT = Path(__file__).resolve().parents[2]
MACRO = "ics55_ecos_sram_512x32_m4_vt2_ports"


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def value(v):
    if isinstance(v, dict):
        return "{ " + ", ".join(json.dumps(k) + " = " + value(x) for k, x in v.items()) + " }"
    if isinstance(v, list):
        return "[" + ", ".join(value(x) for x in v) + "]"
    return json.dumps(v)


def filelist(source, path, evidence, stack=()):
    """The repository's .f entries are root-relative, including nested lists."""
    path = path.resolve()
    if path in stack:
        raise ValueError(f"recursive filelist: {path}")
    evidence[str(path.relative_to(source))] = sha256(path)
    result = []
    for raw in path.read_text().splitlines():
        line = raw.split("//", 1)[0].strip()
        if not line:
            continue
        if line.startswith("-f "):
            result.extend(filelist(source, source / line[3:].strip(), evidence, (*stack, path)))
        elif line.startswith("+incdir+"):
            for directory in line[len("+incdir+"):].split("+"):
                inc = source / directory
                result.append("+incdir+" + str(inc))
                for f in sorted(inc.rglob("*")):
                    if f.is_file():
                        evidence[str(f.relative_to(source))] = sha256(f)
        elif line.startswith("+define+"):
            result.append(line)
        elif line.startswith(("-", "+")):
            raise ValueError(f"unhandled filelist option: {line}")
        else:
            f = (source / line).resolve()
            evidence[str(f.relative_to(source))] = sha256(f)
            result.append(str(f))
    return result


def timing_fields(sdc, frequency):
    """Preserve commands in ECC's required five-field input, without weakening exceptions.

    ECC adds its own automatic constraints around these groups. The generated
    script must therefore be audited; this conversion alone is not acceptance.
    """
    primary, generated, remaining = [], [], []
    pending = ""
    for line in sdc.splitlines():
        pending += line + "\n"
        if line.rstrip().endswith("\\"):
            continue
        command = pending.strip()
        if command.startswith("create_clock "):
            if "-name SYS -period $SYS_PERIOD_NS" not in command:
                raise ValueError("unreviewed primary clock form")
            primary.append(command.replace("$SYS_PERIOD_NS", f"{1000 / frequency:.12g}"))
        elif command.startswith("create_generated_clock "):
            generated.append(command)
        elif command.startswith("set_propagated_clock "):
            pass  # ECC selects ideal or propagated clocks according to physical stage.
        else:
            remaining.append(pending.rstrip())
        pending = ""
    if pending or len(primary) != 1 or len(generated) != 1:
        raise ValueError("unexpected clock count or unterminated continuation")
    body = "\n".join(remaining)
    divider = body.index("# Timing exception")
    return {"primary_clocks": "\n".join(primary), "generated_clocks": "\n".join(generated),
            "clock_groups": "", "io_constraints": body[:divider],
            "timing_exceptions": body[divider:]}


def mapped_constraints(sdc, branch, chip, static_io_cases=False):
    """Translate legacy-flow register aliases to ECC's preserved RTL names.

    Counts are checked by STA after linking. Never silently accept an empty
    synchronizer exception. These patterns refer only to first-stage D pins.
    """
    checks = []
    if chip and branch in ["gpio", "timer", "pwm", "wdg"]:
        old = "set_false_path -to [get_pins -hierarchical u_soc.gpio_*_meta/D]"
        new = "set_false_path -from [get_ports gpio*] -to $ecc_gpio_meta"
        if old not in sdc:
            raise ValueError("unreviewed GPIO exception")
        checks.append(("gpio_meta", "*gpio.sync_meta_*_reg_p/D", 8))
        sdc = sdc.replace(old, new)
    if branch in ["timer", "pwm", "wdg"]:
        for prefix in ("u_soc.", ""):
            old = f"[get_pins -hierarchical {{{prefix}gptimer_ext_meta/D {prefix}gptimer_cap_meta/D}}]"
            sdc = sdc.replace(old, "$ecc_timer_meta")
        checks.append(("timer_meta", "*gptimer.ext_meta_reg_p/D *gptimer.cap_meta_reg_p/D", 2))
    if branch == "wdg":
        for prefix in ("u_soc.", ""):
            sdc = sdc.replace(f"[get_pins -hierarchical {prefix}wdg_rtc_meta/D]", "$ecc_wdg_meta")
        # Only GPIO bit 5 reaches this first-stage D. Using the port bus avoids
        # Tcl glob ambiguity for a literal bracket in a scalar bit name.
        sdc = sdc.replace("[get_ports {gpio[5]}]", "[get_ports gpio*]")
        sdc = sdc.replace("[get_ports {gpio_i[5]}]", "[get_ports gpio_i*]")
        checks.append(("wdg_meta", "*wdg.rtc_meta_reg_p/D", 1))
    preamble = ["# ECC mapped-name adapter; fail closed on missing synchronizers."]
    for label, pattern, count in checks:
        preamble += [f"set ecc_{label} [get_pins -hierarchical {{{pattern}}}]",
                     f'if {{[llength $ecc_{label}] != {count}}} {{error "ECC {label}: expected {count} first-stage D pins"}}',
                     f'puts "ECC_CONSTRAINT_MATCH {label} [llength $ecc_{label}]"']
    if static_io_cases:
        if not chip:
            raise ValueError("static IO modes apply only to the CDG chip boundary")
        preamble.append("# RTL-fixed tc_io directions. GPIO and I2C dynamic output enables are not constrained.")
        for cell, output in [("clk",False),("reset",False),("uart_rx",False),("spi_miso",False),
                             ("uart_tx",True),("fault",True),("spi_sck",True),("spi_mosi",True),("spi_cs",True)]:
            for pin, level in [("IE",int(not output)),("OE",int(output))]:
                preamble += [f"set ecc_io_mode [get_pins -hierarchical {{*u_{cell}_pad.u_PDBSDU/{pin}}}]",
                             f'if {{[llength $ecc_io_mode] != 1}} {{error "ECC CDG {cell}/{pin}: expected one mode pin"}}',
                             f"set_case_analysis {level} $ecc_io_mode"]
        preamble.append('puts "ECC_CONSTRAINT_MATCH static_cdg_direction_pins 18"')
    return "\n".join(preamble) + "\n" + sdc.replace("set_propagated_clock [all_clocks]", "# Clock propagation is selected by ECC for each physical phase.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("branch")
    parser.add_argument("--case", default="core-baseline-100")
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--boundary", choices=["core", "chip"], default="core")
    parser.add_argument("--frequency", type=float, default=100.0)
    parser.add_argument("--utilization", type=float, default=0.4)
    parser.add_argument("--density", type=float, default=0.4)
    parser.add_argument("--padding", type=int, default=1)
    parser.add_argument("--frozen-sdc", action="store_true",
                        help="Use ECC's existing-workspace full-SDC loader via a recorded workspace input adapter")
    parser.add_argument("--sizer-conservative-slew", action="store_true",
                        help="Use a stricter global slew target inside Sizer/OpenROAD while retaining native STA pin scope")
    parser.add_argument("--native-pattern-slew", action="store_true",
                        help="Use reviewed native target patterns to avoid power-parser collection scaling; requires the Sizer compatibility branch")
    parser.add_argument("--static-io-cases", action="store_true",
                        help="Explicitly constrain only the nine RTL-fixed CDG IE/OE mode pairs")
    parser.add_argument("--generated-clock-in-io", action="store_true",
                        help="Keep identical generated-clock SDC in the IO field; avoid ECC's unsupported collection loop")
    parser.add_argument("--pg-access-lef", type=Path,
                        help="Conservative SRAM PG access LEF with a matching GDS coverage audit")
    parser.add_argument("--macro-placements", type=Path,
                        help="JSON with all 32 fixed macro placements for a distinct experiment")
    parser.add_argument("--dont-use-list", type=Path,
                        help="Explicit JSON cell exclusion list, preserving baseline PDK exclusions")
    parser.add_argument("--io-core-pdn", type=Path,
                        help="JSON grid/connection parameters for an independently checked CDG PDN experiment")
    parser.add_argument("--m2-rail-legalization", action="store_true",
                        help="Enable native soft M2 power-rail legalization through a recorded workspace input adapter")
    args = parser.parse_args()
    if args.sizer_conservative_slew and (args.boundary != "chip" or not args.frozen_sdc):
        parser.error("--sizer-conservative-slew requires --boundary chip --frozen-sdc")
    if args.native_pattern_slew and not args.sizer_conservative_slew:
        parser.error("--native-pattern-slew requires --sizer-conservative-slew")
    if args.static_io_cases and (args.boundary != "chip" or not args.frozen_sdc):
        parser.error("--static-io-cases requires --boundary chip --frozen-sdc")
    if args.io_core_pdn and args.boundary != "chip":
        parser.error("--io-core-pdn requires --boundary chip")
    if not (0.01 <= args.utilization <= 1 and 0.1 <= args.density <= 1):
        parser.error("invalid utilization/density")
    if not (0 < args.frequency <= 10000 and 0 <= args.padding <= 64):
        parser.error("invalid frequency/padding")
    campaign = json.loads((ROOT / "backend/ecc/campaign.json").read_text())
    branch = next(b for b in campaign["scope"] if b["id"] == args.branch)
    source = (args.source or ROOT / ".local/ecc_campaign/sources" / args.branch).resolve()
    pdk = args.pdk.resolve()
    actual_sha = git(source, "rev-parse", "HEAD")
    if git(source, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("commit source changes before preparing evidence")
    if git(pdk, "rev-parse", "HEAD") != campaign["pdk"]["sha"]:
        raise ValueError("PDK SHA differs from campaign lock")
    if git(pdk, "diff", "--name-only", "HEAD"):
        raise ValueError("tracked PDK content modified")
    project = ROOT / "build/ecc/projects" / args.branch / args.case
    if project.exists():
        raise FileExistsError(f"use a new case name; refusing to replace {project}")
    evidence = {}
    chip = args.boundary == "chip"
    top = "rv32_asic_top" if chip else "rv32_soc"
    files = filelist(source, source / ("rtl/rv32_chip.f" if chip else "rtl/rv32_soc.f"), evidence)
    if chip and "+define+PDK_CX55_CDG" not in files:
        raise ValueError("chip boundary requires a committed CDG migration source")
    std = pdk / "IP/STD_cell"
    lefs, gds = [], []
    for vt in ("SVT", "LVT", "HVT"):
        d = std / f"ICsprout55_SC9T_BASIC_{vt}"
        lefs.append(d / "lef" / f"ICsprout55_9T{vt}_basic.lef")
        gds.append(d / "gds" / f"ICsprout55_9T{vt}_basic.gds")
    macro = source / "lib/sram" / MACRO
    lefs.append(macro / f"{MACRO}.lef")
    gds.append(macro / f"{MACRO}.gds")
    pg_access_audit = None
    adapter_views = []
    if args.pg_access_lef:
        derived = args.pg_access_lef.resolve()
        audit = derived.with_suffix('.audit.json')
        pg_access_audit = json.loads(audit.read_text())
        original = macro / f"{MACRO}.lef"
        if (sha256(original) != pg_access_audit['original_lef_sha256'] or
                sha256(macro / f"{MACRO}.gds") != pg_access_audit['original_gds_sha256'] or
                sha256(derived) != pg_access_audit['derived_lef_sha256'] or
                not (pg_access_audit['non_pg_content_identical'] or
                     (pg_access_audit.get('signal_pins_and_original_obstructions_identical') and
                      pg_access_audit.get('removed_pg_metal_preserved_as_obstructions')))):
            raise ValueError('PG access adapter does not match the frozen macro views')
        lefs[-1] = derived
        adapter_views = [original, audit]
    if chip:
        for leaf in ["IC055L_GPIO3P3V_CDG_6M.lef", "IC055L_PAD_1P6M_5IM_T4M2.lef"]:
            lefs.append(pdk / "IP/IO/lef" / leaf)
        for leaf in ["IC055L_GPIO3P3V_CDG_6M_0901.gds", "IC055L_PAD_1P6M_5IM_T4M2.gds"]:
            gds.append(pdk / "IP/IO/gds" / leaf)
    corners = [
        ("MAX", 125, "ss_v1p08_125c", "ss1p08v125ccmax"),
        ("WCL", -40, "ss_v1p08_-40c", "ss1p08vm40ccmax"),
        ("TYP", 25, "tt_v1p2_25c", "tt1p2v25cctyp"),
        ("MIN", -40, "ff_v1p32_-40c", "ff1p32vm40ccmin"),
        ("ML", 125, "ff_v1p32_125c", "ff1p32v125ccmin"),
    ]
    liberties = []
    for name, temperature, suffix, mem_suffix in corners:
        paths = [std / f"ICsprout55_SC9T_BASIC_{vt}" / "liberty" /
                 f"ICsprout55_9T{vt}_{suffix}_basic_nldm.lib" for vt in ("SVT", "LVT", "HVT")]
        paths.append(macro / f"{MACRO}_{mem_suffix}.lib")
        if chip:
            io_suffix = {"MAX": "ss_v1p08_v2p97_125c", "WCL": "ss_v1p08_v2p97_m40c",
                         "TYP": "tt_v1p20_v3p30_25c", "MIN": "ff_v1p32_v3p63_m40c",
                         "ML": "ff_v1p32_v3p63_125c"}[name]
            paths.append(pdk / "IP/IO/liberty" / f"ic055l_gpio3p3v_cdg_{io_suffix}_nldm.lib")
        liberties.append({"corner": name, "temperature": temperature, "path": list(map(str, paths))})
    views = lefs + gds + adapter_views + [Path(p) for corner in liberties for p in corner["path"]]
    views += [pdk / "prtech/techLEF/N551P6M_ecos.lef", pdk / "techfile/icsprout55.layermap"]
    views += sorted((pdk / "techfile").glob("*.tech")) + sorted((pdk / "techfile").glob("*.captab"))
    io_core_pdn = None
    if args.io_core_pdn:
        pdn_path = args.io_core_pdn.resolve()
        io_core_pdn = json.loads(pdn_path.read_text())
        if set(io_core_pdn) != {'io_core_connect','stripe','connect_layers'}:
            raise ValueError('PDN experiment may only specify connection policy, stripes and layer pairs')
        policy = io_core_pdn['io_core_connect']
        if policy.get('enable') is not True or policy.get('fail_on_unresolved') is not True:
            raise ValueError('IO-to-core connection and unresolved-port failure must stay enabled')
        views.append(pdn_path)
    # Fail before creating a project when a required physical/timing view is absent.
    view_hashes = {str(p): sha256(p) for p in views}
    sdc_source = source / "backend/rv32" / ("chip_sta.sdc" if chip else "sta.sdc")
    evidence[str(sdc_source.relative_to(source))] = sha256(sdc_source)
    project.mkdir(parents=True)
    (project / "sources.f").write_text("\n".join(files) + "\n")
    sdc = f"# Source-bound ECC constraints; {actual_sha}\nset SYS_PERIOD_NS {1000 / args.frequency:.12g}\n"
    sdc += sdc_source.read_text()
    (project / "constraints.sdc").write_text(sdc)
    if args.frozen_sdc:
        mapped = mapped_constraints(sdc, args.branch, chip, args.static_io_cases)
        if args.sizer_conservative_slew:
            from sdc_compat import conservative_sizer_slew
            mapped = conservative_sizer_slew(mapped)
        if args.native_pattern_slew:
            from native_slew_patterns import native_pattern_slew
            mapped = native_pattern_slew(mapped)
        (project / "mapped_constraints.sdc").write_text(mapped)
    timing = timing_fields(sdc, args.frequency)
    if args.generated_clock_in_io:
        timing["io_constraints"] = timing["generated_clocks"] + "\n" + timing["io_constraints"]
        timing["generated_clocks"] = ""
    (project / "timing_inputs.toml").write_text(
        "# ECC five-field input; source commands retained, generated additions require audit.\n" +
        "\n\n".join(k + " = " + value(v) for k, v in timing.items()) + "\n")
    signoff = {c[0]: (["TYPICAL"] if c[0] == "TYP" else ["Cbest", "Cworst", "RCbest", "RCworst"])
               for c in corners}
    sections = {
        "design": {"name": f"minidemo_{args.branch}", "top": top, "rtl": ["sources.f"],
                   "clock_port": "clk", "frequency_mhz": args.frequency, "sdc": "timing_inputs.toml"},
        "pdk": {"name": "ics55", "root": str(pdk)},
        "pdk.overrides": {"lefs": list(map(str, lefs)), "libs": liberties[0]["path"],
                          "gds": list(map(str, gds))},
        "flow": {"preset": "rtl2gds", "skip_steps": [], "lec_engine": "kepler_formal"},
        "params.floorplan": {"core_util": args.utilization, "core_margin": [20.0, 20.0]},
        "params.step.placement.place": {"target_density": args.density,
                                         "cell_padding_sites": args.padding, "num_threads": 16},
        "params.sta": {"liberty": liberties, "signoff": [signoff], "max_parallel_corners": 2},
    }
    if args.macro_placements:
        placements = json.loads(args.macro_placements.read_text())
        if len(placements) != 32 or len({x['instance'] for x in placements}) != 32:
            raise ValueError('expected all 32 distinct macro placements')
        if any(x['x'] < 0 or x['y'] < 0 for x in placements):
            raise ValueError('negative macro coordinate')
        sections['params.macro'] = {'placements': placements}
    if args.dont_use_list:
        exclusions = json.loads(args.dont_use_list.read_text())
        if not isinstance(exclusions,list) or not exclusions or any(not isinstance(x,str) or not x for x in exclusions):
            raise ValueError('invalid cell exclusion list')
        sections['pdk.overrides']['dont_use'] = exclusions
    if chip:
        io_def = {
            "corner": {"master": "PCORNER"}, "signal_masters": ["PDBSDU"],
            "power_members": [
                {"master": "PVDD1", "pin": "VDD", "net_pattern": ["VDD"]},
                {"master": "PVSS1", "pin": "VSS", "net_pattern": ["VSS"]},
                {"master": "PVDD2", "pin": "VDDD", "net_pattern": ["VDDD"]},
                {"master": "PVSS2", "pin": "VSSD", "net_pattern": ["VSSD"]}],
            "ring_cells": [{"master": "PVDDPOC", "count": 1}],
            "filler_masters": [{"master": name, "width_micron": width} for name, width in
                               [("PFILL10", 10), ("PFILL5", 5), ("PFILL2", 2), ("PFILL1", 1),
                                ("PFILL01", .1), ("PFILL001", .01), ("PFILL0005", .005), ("PFILL0001", .001)]]}
        (project / "io.json").write_text(json.dumps(io_def, indent=2) + "\n")
        sections["params.floorplan"]["core_margin"] = [160.0, 160.0]
        sections["params.floorplan.die_builder"] = {"mode": "die_size",
                                                   "die_size": {"width_micron": 1600.0, "height_micron": 1600.0}}
        sections["params.floorplan.io_placer"] = {"mode": "io_cell", "io_cell": {
            "definition_file_path": str(project / "io.json"), "power": {"target_group_spacing": 15.0}}}
        # Keep POC as its own ring net driven by PVDDPOC; never short it to VSS.
        # LEF/Liberty classify POC as ground even though its startup value is dynamic.
        connections = [{"net_name": n, "instance_pin_name": n, "is_power": n in ["VDD", "VDDD"]}
                       for n in ["VDD", "VSS", "VDDD", "VSSD", "POC"]]
        connections += [{"net_name": "VDD", "instance_pin_name": "VNW", "is_power": True},
                        {"net_name": "VSS", "instance_pin_name": "VPW", "is_power": False}]
        sections["params.floorplan.pdn_generator"] = {"core_power_net": "VDD", "core_ground_net": "VSS",
                                                      "global_connect": connections}
        if io_core_pdn:
            sections["params.floorplan.pdn_generator"].update(io_core_pdn)
    config = "\n\n".join("[" + k + "]\n" + "\n".join(f"{n} = {value(v)}" for n, v in d.items())
                            for k, d in sections.items()) + "\n"
    tomllib.loads(config)
    (project / "ecc.toml").write_text(config)
    record = {"schema": 1, "branch": branch, "source_sha": actual_sha,
              "source_files": evidence, "pdk": campaign["pdk"], "view_sha256": view_hashes,
              "parameters": {k:str(v) if isinstance(v,Path) else v for k,v in vars(args).items()} | {"pdk": str(pdk), "source": str(source)},
              "design_boundary": "chip_signal_io_with_padframe_exploration" if chip else "internal_soc_not_full_chip",
              "macro_count_expected": 32,
              "io_count_expected": (9 if args.branch == "base" else 11 if args.branch in ["i2c", "plic"] else 19) if chip else 0,
              "constraint_method": "five-field input; preserves source commands but generated ECC additions require audit",
              "config_sha256": sha256(project / "ecc.toml"),
              "timing_input_sha256": sha256(project / "timing_inputs.toml"),
              "constraint_sha256": sha256(project / "constraints.sdc")}
    record["preparer_sha256"] = sha256(Path(__file__).resolve())
    if pg_access_audit:
        record['pg_access_adapter'] = pg_access_audit
    if args.macro_placements:
        record['macro_placements_sha256'] = sha256(args.macro_placements)
    if args.dont_use_list:
        record['dont_use_list_sha256'] = sha256(args.dont_use_list)
    if args.frozen_sdc:
        record["mapped_constraint_sha256"] = sha256(project / "mapped_constraints.sdc")
        record["constraint_method"] = "frozen full SDC through recorded workspace adapter; no auto IO budgets or multicycles"
    if args.sizer_conservative_slew:
        record['sizer_slew_adapter'] = {
            'scope': 'Stricter global 0.75ns target only inside OpenROAD/Sizer; native STA retains original core-pin target',
            'implementation_detection': 'ord::get_db exists',
            'script_sha256': sha256(ROOT / 'backend/ecc/sdc_compat.py'),
            'native_signoff_target_unchanged': True,
            'source_io_budgets_fanout_exceptions_unchanged': True,
        }
    if args.native_pattern_slew:
        record['native_slew_pattern_adapter'] = {
            'scope': 'Same native core-pin patterns and 0.75ns limit; filter empty alternatives. Sizer global branch unchanged.',
            'script_sha256': sha256(ROOT / 'backend/ecc/native_slew_patterns.py'),
            'validation_reference': 'backend/ecc/reports/power_constraint_scaling.json',
            'acceptance': 'Input adaptation only; full implementation and native gates remain required',
        }
    if chip:
        record["io_definition_sha256"] = sha256(project / "io.json")
        record["physical_open_items"] = ["bonding PAD overlay not yet inserted", "POC/PG connectivity requires audit",
                                          "power-group count and ESD distances require audit", "no foundry EMIR input"]
    (project / "inputs.json").write_text(json.dumps(record, indent=2) + "\n")
    print(project)


if __name__ == "__main__":
    main()
