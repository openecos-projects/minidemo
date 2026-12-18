"""Find MET1 pin-access vias touching independent spacing markers."""

from collections import defaultdict
from decimal import Decimal
import re
import sys
from pathlib import Path


def dbu(value):
    scaled = Decimal(value) * 1000
    if scaled != int(scaled):
        raise ValueError(f"Non-integral marker coordinate {value}")
    return int(scaled)


def marked_access(report, design):
    """Only match the horizontal 170 x 90 nm landing defined by physical.tcl."""
    if not re.search(r"^UNITS DISTANCE MICRONS 1000 ;$", design, re.M):
        raise ValueError("Expected nanometre DEF units")
    boxes = defaultdict(list)
    for entry in report.split("violation type:")[1:]:
        if entry.splitlines()[0].strip() != "Metal Spacing":
            continue
        match = re.search(
            r"bbox = \(([\d.]+), ([\d.]+)\) - \(([\d.]+), ([\d.]+)\) on Layer MET1\b",
            entry,
        )
        if match:
            for net in re.findall(r"net:(\S+)", entry):
                if net not in {"VDD", "VSS", "one_", "zero_"}:
                    boxes[net].append(tuple(map(dbu, match.groups())))
    points = set()
    nets = design.split("\nNETS ", 1)[1].split("\nEND NETS", 1)[0]
    for record in re.finditer(r"^\s*- (\S+) ([^;]+);", nets, re.M):
        if record[1] not in boxes:
            continue
        for via in re.finditer(
            r"(?:ROUTED|NEW) MET1 \( (\d+) (\d+) \) PDK_VIA1_HV\b", record[2]
        ):
            x, y = map(int, via.groups())
            for left, bottom, right, top in boxes[record[1]]:
                if left <= x + 85 and right >= x - 85 and bottom <= y + 45 and top >= y - 45:
                    points.add((x, y))
    return sorted(points)


def write_plan(report, design, target):
    points = marked_access(report.read_text(), design.read_text())
    with target.open("x") as stream:
        for x, y in points:
            print(x, y, file=stream)
    return points


if __name__ == "__main__":
    print("MARKED_ACCESS", len(write_plan(*map(Path, sys.argv[1:]))))
