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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("branch")
    parser.add_argument("--case", default="core-baseline-100")
    parser.add_argument("--pdk", type=Path, required=True)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--frequency", type=float, default=100.0)
    parser.add_argument("--utilization", type=float, default=0.4)
    parser.add_argument("--density", type=float, default=0.4)
    parser.add_argument("--padding", type=int, default=1)
    parser.add_argument("--generated-clock-in-io", action="store_true",
                        help="Keep identical generated-clock SDC in the IO field; avoid ECC's unsupported collection loop")
    args = parser.parse_args()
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
    files = filelist(source, source / "rtl/rv32_soc.f", evidence)
    std = pdk / "IP/STD_cell"
    lefs, gds = [], []
    for vt in ("SVT", "LVT", "HVT"):
        d = std / f"ICsprout55_SC9T_BASIC_{vt}"
        lefs.append(d / "lef" / f"ICsprout55_9T{vt}_basic.lef")
        gds.append(d / "gds" / f"ICsprout55_9T{vt}_basic.gds")
    macro = source / "lib/sram" / MACRO
    lefs.append(macro / f"{MACRO}.lef")
    gds.append(macro / f"{MACRO}.gds")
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
        liberties.append({"corner": name, "temperature": temperature, "path": list(map(str, paths))})
    views = lefs + gds + [Path(p) for corner in liberties for p in corner["path"]]
    views += [pdk / "prtech/techLEF/N551P6M_ecos.lef", pdk / "techfile/icsprout55.layermap"]
    views += sorted((pdk / "techfile").glob("*.tech")) + sorted((pdk / "techfile").glob("*.captab"))
    # Fail before creating a project when a required physical/timing view is absent.
    view_hashes = {str(p): sha256(p) for p in views}
    sdc_source = source / "backend/rv32/sta.sdc"
    evidence[str(sdc_source.relative_to(source))] = sha256(sdc_source)
    project.mkdir(parents=True)
    (project / "sources.f").write_text("\n".join(files) + "\n")
    sdc = f"# Source-bound ECC constraints; {actual_sha}\nset SYS_PERIOD_NS {1000 / args.frequency:.12g}\n"
    sdc += sdc_source.read_text()
    (project / "constraints.sdc").write_text(sdc)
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
        "design": {"name": f"minidemo_{args.branch}", "top": "rv32_soc", "rtl": ["sources.f"],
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
    config = "\n\n".join("[" + k + "]\n" + "\n".join(f"{n} = {value(v)}" for n, v in d.items())
                            for k, d in sections.items()) + "\n"
    tomllib.loads(config)
    (project / "ecc.toml").write_text(config)
    record = {"schema": 1, "branch": branch, "source_sha": actual_sha,
              "source_files": evidence, "pdk": campaign["pdk"], "view_sha256": view_hashes,
              "parameters": vars(args) | {"pdk": str(pdk), "source": str(source)},
              "design_boundary": "internal_soc_not_full_chip", "macro_count_expected": 32,
              "constraint_method": "five-field input; preserves source commands but generated ECC additions require audit",
              "config_sha256": sha256(project / "ecc.toml"),
              "timing_input_sha256": sha256(project / "timing_inputs.toml"),
              "constraint_sha256": sha256(project / "constraints.sdc")}
    (project / "inputs.json").write_text(json.dumps(record, indent=2) + "\n")
    print(project)


if __name__ == "__main__":
    main()
