"""Screen opposite-side rectangular enclosure alternatives on merged metal."""

import json
import sys
from pathlib import Path

import klayout.db as k
from spacing import digest


def missing(v, m, options):
    # Erode the metal separately for each alternative. A cut must fit
    # inside a single eroded polygon in at least one orientation.
    for x, y in options:
        if v.is_empty():
            break
        v = v.not_inside(m.sized(-x, -y, 2))
    return v


def main():
    path, out = map(Path, sys.argv[1:])
    out.mkdir(exist_ok=False)
    l = k.Layout()
    l.read(str(path))
    top = l.top_cell()
    assert top.name == "rv32_soc" and abs(l.dbu - 0.001) < 1e-10
    ds = k.DeepShapeStore()
    ds.threads = 2

    def r(a, dt=1):
        region = k.Region(top.begin_shapes_rec(l.layer(a, dt)), ds)
        assert not region.is_empty()
        return region

    sram = r(171, 12)
    results = {}
    for i in [5, 4, 3, 2, 1]:
        name = f"V{i}" if i < 5 else "T4V2"
        v = r(90 + i if i < 5 else 113)
        cases = {"lower": [(40, 0), (0, 40), (30, 30)], "upper": [(20, 5), (5, 20)]}
        if i == 5:
            cases = {"lower": [(50, 10), (10, 50)], "upper": [(20, 20)]}
        for side, layer in [("lower", 80 + i), ("upper", 81 + i if i < 5 else 103)]:
            cuts = v.not_inside(sram) if side == "lower" and i < 5 else v
            fail = missing(cuts, r(layer), cases[side])
            key = name + "_" + side
            results[key] = dict(
                total=v.size(), checked=cuts.size(), flagged=fail.size()
            )
            print(key, results[key], flush=True)
            if fail.size():
                with (out / (key + ".txt")).open("x") as f:
                    for n, p in enumerate(fail.each()):
                        if n == 20000:
                            break
                        print(p, file=f)
    failed = any(r["flagged"] for r in results.values())
    record = dict(
        status="OPEN" if failed else "SCREEN_PASS",
        checks=results,
        gds_sha256=digest(path),
        script_sha256=digest(__file__),
        klayout=k.__version__,
        scope="Rectangular containment proxy. Lower V1-V4 SRAMALL exception only. No TVF edge semantics.",
    )
    (out / "results.json").write_text(json.dumps(record, indent=2) + "\n")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
