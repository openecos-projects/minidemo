"""Identify signal nets touching a DRC marker. Never remove special wires."""

import re
import sys
from pathlib import Path

reports = [Path(p) for p in sys.argv[1:-1]]
nets = set()
for report in reports:
    entries = report.read_text().split("violation type:")[1:]
    assert entries or not report.read_text().strip()
    for entry in entries:
        names = set(re.findall(r"net:(\S+)", entry)) - {"VDD", "VSS", "one_", "zero_"}
        assert names, entry
        nets.update(names)
with Path(sys.argv[-1]).open("x") as f:
    for name in sorted(nets):
        print(name, file=f)
print("REROUTE_SIGNALS", len(nets))
