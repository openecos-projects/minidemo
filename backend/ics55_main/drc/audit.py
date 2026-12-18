"""Cross-check the internal-block candidate and record the remaining risks."""

import json
import re
import sys
from pathlib import Path

if __package__:
    from .access import marked_access
    from .gradient import differences
    from .spacing import digest
else:
    from access import marked_access
    from gradient import differences
    from spacing import digest


def components(path):
    lines = iter(path.read_text().splitlines())
    count = int(next(s for s in lines if s.startswith("COMPONENTS ")).split()[1])
    rows = {}
    for s in lines:
        if s == "END COMPONENTS":
            break
        row = s.split()
        assert row[0] == "-" and row[1] not in rows
        rows[row[1]] = row[2:]
    assert len(rows) == count
    return rows


def verify_logic(base, routed, plan):
    original = components(base / "routed.def")
    candidate = components(routed / "routed.def")
    physical = []
    for i, line in enumerate(plan.read_text().splitlines(), 1):
        cell, x, y, orientation = line.split()
        assert re.fullmatch(r"(FILL(1|2|4|8|16|32)|TAPX1)_9TSVT", cell)
        orient = {"R0": "N", "MX": "FS"}[orientation]
        name = f"PV_ROW_{i}"
        assert candidate.pop(name) == [cell, "+", "FIXED", "(", x, y, ")", orient, ";"]
        physical.append(f" {cell} {name} ();\n")
    assert candidate == original
    logic = (base / "routed.v").read_bytes()
    assert logic.endswith(b"endmodule\n")
    assert (routed / "routed.v").read_bytes() == logic[:-10] + "".join(
        physical
    ).encode() + b"endmodule\n"
    return len(original), len(physical)


def verify_reload(folder, wired, instances, *, rows=True):
    log = (folder / "log").read_text()
    assert re.search(r"^ROUTED 1$", log, re.M)
    assert re.search(r"^RELOAD_COMPLETE$", log, re.M)
    counts = re.findall(r"^NET_COUNTS (\d+) (\d+) (\d+)$", log, re.M)
    assert len(counts) == 1 and int(counts[0][0]) == wired and counts[0][2] == "0"
    assert re.findall(r"^INSTANCES (\d+)$", log, re.M) == [str(instances)]
    if rows:
        for name in ("VDD", "VSS"):
            assert re.search(rf"^SPECIAL {name} [1-9]\d*$", log, re.M), name
    assert (folder / "drc.rpt").read_bytes() == b""


def verify_strict(folder, base, wired, instances):
    initial = folder / "strict"
    repair = folder / "strict_repair"
    report = (initial / "recheck/drc.rpt").read_text()
    netlist = digest(base / "physical/routed.v")
    assert digest(initial / "routed.v") == netlist
    assert repair.exists() == bool(report), "Missing or unexpected strict reroute"
    if report:
        points = marked_access(report, (initial / "routed.def").read_text())
        assert points
        expected = [f"{x} {y}" for x, y in points]
        assert (folder / "access.txt").read_text().splitlines() == expected
        signals = sorted(set(re.findall(r"net:(\S+)", report)) - {"VDD", "VSS", "one_", "zero_"})
        assert signals == (folder / "repair_nets.txt").read_text().splitlines()
        log = (repair / "log").read_text()
        assert re.findall(r"^AVOID_ACCESS (.+)$", log, re.M) == expected
        assert re.findall(r"^RIPUP_COUNT (\d+)$", log, re.M) == [str(len(signals))]
        assert re.findall(r"^REMOVED_ACCESS_GUARDS (\d+)$", log, re.M) == [str(len(points))]
        assert digest(repair / "routed.v") == netlist
    chosen = repair if report else initial
    verify_reload(chosen / "recheck", wired, instances, rows=False)


def sta_script(base, routed, tag):
    source = (base / "post_route" / (tag + ".tcl")).read_text()
    command = re.findall(r"^read_db \{([^}]+)\}$", source, re.M)
    assert len(command) == 1 and Path(command[0]).is_absolute()
    assert Path(command[0]).samefile(base / "physical/routed.odb")
    return source.replace(
        f"read_db {{{command[0]}}}", f"read_db {{{routed / 'routed.odb'}}}"
    )


def verify_sta(base, routed):
    results = {}
    for suffix in ["", "_ff125", "_ffm40", "_ss125", "_ssm40"]:
        tag = "sta" + suffix + "_10"
        path = routed / "sta" / tag
        assert path.with_suffix(".tcl").read_text() == sta_script(base, routed, tag)
        text = path.with_suffix(".log").read_text()
        assert not re.search(r"VIOLATED|\[ERROR|unconstrained", text, re.IGNORECASE)
        assert "Path Group: SPI_SCK" in text and "Path Group: SYS" in text
        assert "Finished with result: success" in text
        setup, hold = map(
            float, re.findall(r"^worst slack ([-.0-9]+)$", text, re.MULTILINE)
        )
        assert min(setup, hold) >= 0
        results[suffix.lstrip("_") or "tt"] = [setup, hold]
    return results


def verify_fill(routed, final, scripts, stream):
    h = digest(final / "rv32_soc.gds")
    assert digest(routed / "rv32_soc.gds") == stream["sha256"], "Changed pre-fill GDS"
    checks = json.loads((final / "check.json").read_text())
    fill = json.loads((final / "rv32_soc.fill.json").read_text())
    for record, name in [(checks, "check_fill.py"), (fill, "metal_fill.py")]:
        assert digest(scripts / name) == record["script"], name
        assert record["output"] == h and record["input"] == stream["sha256"]
        if (scripts / "fill_boundary.py").is_file():
            assert record["def_sha256"] == digest(routed / "routed.def"), name
    assert checks["status"] == "SCREEN_PASS" and checks["counts"] == fill["tiles"]
    if (scripts / "balance_fill.py").is_file() or "solver" in fill:
        assert fill["modules"] == {
            name: digest(scripts / name)
            for name in ("balance_fill.py", "pack_m4.py", "fill_boundary.py")
        }
        solver = fill["solver"]
        assert solver["version"].startswith("Z3 version ") and solver["inputs"]
        for tool, value in solver["inputs"].items():
            assert digest(tool) == value, tool
        records = final / "rv32_soc.solver"
        assert records.is_dir()
        assert solver["outputs"] == {
            str(p.relative_to(records)): digest(p) for p in records.glob("*/*")
        }
        assert set(fill["selection"]) == set(fill["tiles"])
        for layer, result in fill["selection"].items():
            if result["status"] == "BALANCED":
                assert result["retained_tiles"] == checks["counts"][layer]
    return h, fill


def verify_gradient(density, data):
    assert set(data["grids"]) == {"50", "100"}
    assert all(set(grid) == set(density["layers"]) for grid in data["grids"].values())
    for layer, record in density["layers"].items():
        windows = record["windows"]
        lo, hi = (0.2, 0.85) if layer == "T4M2" else (0.1, 0.8)
        assert {(x, y) for x, y, v in windows} == {
            (x, y) for x in range(0, 1101, 50) for y in range(0, 1101, 50)
        }
        assert len(windows) == 529 and all(lo <= v <= hi for x, y, v in windows)
        for pitch, grid in data["grids"].items():
            delta = list(differences(windows, int(pitch)))
            flagged = [p for p in delta if p[-1] > 0.2 + 1e-12]
            assert grid[layer]["pairs"] == flagged and grid[layer]["flagged"] == len(
                flagged
            )
    assert data["status"] == (
        "OPEN"
        if any(r["flagged"] for grid in data["grids"].values() for r in grid.values())
        else "SCREEN_PASS"
    )


def audit(base, plan, routed, final, scripts=None):
    if not __debug__:
        raise RuntimeError("Python assertions required")
    scripts = scripts or Path(__file__).resolve().parent

    def get(path):
        return json.loads(path.read_text())

    def bind(path, expected):
        assert digest(path) == expected, path

    original, cells = verify_logic(base / "physical", routed, plan)
    post_route = get(base / "post_route/results.json")
    if (scripts / "access.py").is_file():
        verify_strict(routed.parent, base, post_route["wired_nets"], original)
    verify_reload(routed / "recheck", post_route["wired_nets"], original + cells)
    sta = verify_sta(base, routed)
    stream = get(routed / "rv32_soc.stream.json")
    assert stream["instances"] == cells + original
    assert stream["inputs"].get(str((routed / "routed.def").resolve())) == digest(
        routed / "routed.def"
    )
    for path, h in stream["inputs"].items():
        bind(path, h)
    h, fill = verify_fill(routed, final, scripts, stream)
    for filename, name in [
        ("geometry/results", "geometry"),
        ("enclosure/results", "enclosure"),
        ("spacing", "spacing"),
        ("density", "density"),
        ("gradient", "gradient"),
    ]:
        data = get(final / (filename + ".json"))
        assert data["gds_sha256"] == h
        bind(
            scripts / (name + ".py"),
            data["program_sha256" if name == "spacing" else "script_sha256"],
        )
        if name != "gradient":
            assert data["status"] == "SCREEN_PASS"
    bind(final / "density.json", data["input_sha256"])
    spacing = get(final / "spacing.json")
    assert spacing.get("wired_nets", post_route["wired_nets"]) == post_route["wired_nets"]
    bind(routed / "routed.def", spacing["def_sha256"])
    assert not any(c["different_net"] for c in spacing["cuts"].values())
    assert spacing["cuts"]["T4V2"]["same_net"] == 0
    counts = get(final / "geometry/results.json")["counts"]
    assert len(counts) == 50 and not any(counts.values())
    covers = get(final / "enclosure/results.json")["checks"]
    assert len(covers) == 10 and all(
        r["checked"] > 0 and r["flagged"] == 0 for r in covers.values()
    )
    density = get(final / "density.json")
    assert density["misses"] == 0 and set(density["layers"]) == {
        "M1",
        "M2",
        "M3",
        "M4",
        "M5",
        "T4M2",
    }
    verify_gradient(density, data)
    return dict(
        gradient_status=data["status"],
        scope="rv32_soc signal routing and GDS subset only",
        signoff="NOT_RUN",
        gds_sha256=h,
        physical_only=cells,
        dummy_tiles=sum(fill["tiles"].values()),
        routed_vias=sum(a["cuts"] for a in spacing["cuts"].values()),
        original_global_route_estimate_setup_hold_ns=sta,
        gradient_proxy={
            pitch: sum(r["flagged"] for r in layers.values())
            for pitch, layers in data["grids"].items()
        },
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Python assertions required")
    summary = audit(*(Path(p).resolve() for p in sys.argv[1:]))
    print(json.dumps(summary, indent=2))
