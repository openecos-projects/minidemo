#!/usr/bin/env python3
"""Independently count DEF components and sum their LEF footprints.

This is a geometry/accounting audit, not DRC, LVS or a substitute signoff gate.
It avoids the native uint32 width*height overflow observed for our SRAMs.
"""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path
import re


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(def_path, lefs):
    masters = {}
    for lef in lefs:
        name = None
        pin = None
        for line in lef.read_text().splitlines():
            match = re.match(r"\s*MACRO\s+(\S+)", line)
            if match:
                name = match[1]
                if name in masters:
                    raise ValueError(f"duplicate LEF master {name}")
                masters[name] = {"pins": {}}
                pin = None
            if name is None:
                continue
            match = re.match(r"\s*PIN\s+(\S+)\s*$", line)
            if match:
                pin = match[1]
                # LEF's default pin USE is SIGNAL. Explicit POWER/GROUND
                # pins do not make a filler or tap a functional cell.
                masters[name]["pins"][pin] = "SIGNAL"
            match = re.match(r"\s*USE\s+(\S+)\s*;", line)
            if match and pin is not None:
                masters[name]["pins"][pin] = match[1]
            if pin is not None and line.strip() == "END " + pin:
                pin = None
            match = re.match(r"\s*SIZE\s+([\d.]+)\s+BY\s+([\d.]+)\s*;", line)
            if match:
                masters[name].update(width=Decimal(match[1]), height=Decimal(match[2]))
            match = re.match(r"\s*CLASS\s+([^;]+);", line)
            if match:
                # A pad PIN/PORT may later contain CLASS CORE. The macro's
                # initial CLASS remains the component classification.
                masters[name].setdefault("class", match[1].strip())
            if line.strip() == "END " + name:
                name = None
    text = gzip.open(def_path, "rt").read() if def_path.suffix == ".gz" else def_path.read_text()
    units = Decimal(re.search(r"UNITS DISTANCE MICRONS (\d+)\s*;", text)[1])
    section = re.search(r"\bCOMPONENTS (\d+)\s*;(.*?)END COMPONENTS", text, re.S)
    entries = re.findall(r"^\s*-\s+(\S+)\s+(\S+)(.*?);", section[2], re.S | re.M)
    if len(entries) != int(section[1]):
        raise ValueError("DEF component count mismatch")
    counts = Counter()
    areas = defaultdict(Decimal)
    class_counts = Counter()
    role_counts = Counter()
    role_areas = defaultdict(Decimal)
    blocks = []
    for instance, master, body in entries:
        m = masters[master]  # Missing physical view is a hard failure.
        width, height = m["width"], m["height"]
        counts[master] += 1
        group = m.get("class", "UNSPECIFIED")
        class_counts[group] += 1
        areas[group] += width * height
        if group.split()[0] == "CORE":
            signal_pins = [use for use in m["pins"].values() if use not in ["POWER", "GROUND"]]
            role = "core_with_signal_pins" if signal_pins else "core_without_signal_pins"
        else:
            role = group
        role_counts[role] += 1
        role_areas[role] += width * height
        if group == "BLOCK":
            placement = re.search(r"\+\s+(FIXED|PLACED|COVER)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\S+)", body)
            if placement is None:
                raise ValueError(f"macro is unplaced: {instance}")
            x, y = Decimal(placement[2]) / units, Decimal(placement[3]) / units
            if placement[4] in ["E", "W", "FE", "FW"]:
                width, height = height, width
            blocks.append((instance, x, y, x + width, y + height))
    overlaps = []
    for i, a in enumerate(blocks):
        for b in blocks[i + 1:]:
            dx, dy = min(a[3], b[3]) - max(a[1], b[1]), min(a[4], b[4]) - max(a[2], b[2])
            if dx > 0 and dy > 0:
                overlaps.append({"a": a[0], "b": b[0], "area_um2": str(dx * dy)})
    return {"schema": 2, "scope": "DEF/LEF footprint accounting and BLOCK pair overlap only",
            "def": str(def_path), "def_sha256": sha(def_path),
            "lef_sha256": {str(p): sha(p) for p in lefs},
            "audit_script_sha256": sha(Path(__file__).resolve()),
            "instances": len(entries), "total_footprint_um2": str(sum(areas.values())),
            "class_counts": dict(class_counts), "class_area_um2": {k: str(v) for k, v in areas.items()},
            "role_counts": dict(role_counts), "role_area_um2": {k: str(v) for k, v in role_areas.items()},
            "role_definition": "CORE classified by LEF pins: POWER/GROUND-only or zero-pin cells are excluded from core_with_signal_pins; ties, buffers and clock cells remain included. This is not an RTL gate count.",
            "master_counts": dict(sorted(counts.items())), "block_overlaps": overlaps,
            "not_checked": ["standard-cell overlap", "routing DRC", "connectivity/LVS", "power/ESD", "GDS signoff"]}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("project", type=Path)
    p.add_argument("def_file", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--workspace", help="Use the actual workspace LEFs, including a frozen access adapter")
    args = p.parse_args()
    inputs = json.loads((args.project / "inputs.json").read_text())
    if args.workspace:
        config = json.loads((args.project / args.workspace / 'config/db_ecc.json').read_text())
        lefs = [Path(v) for v in [config['INPUT']['tech_lef_path'], *config['INPUT']['lef_paths']]]
    else:
        lefs = [Path(path) for path in inputs["view_sha256"] if path.endswith(".lef")]
    for lef in lefs:
        if sha(lef) != inputs["view_sha256"][str(lef)]:
            raise ValueError(f"LEF changed: {lef}")
    result = audit(args.def_file, lefs)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: result[k] for k in ["instances", "total_footprint_um2", "class_counts", "role_counts", "role_area_um2", "block_overlaps"]}))


if __name__ == "__main__":
    main()
