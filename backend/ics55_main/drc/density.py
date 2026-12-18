"""Block-level D_1 metal window estimate. Keep all density misses visible."""

import json
import sys
from pathlib import Path

import klayout.db as k
from spacing import digest

STEP = 50000
N = 24


def grid(r):
    if r.is_empty():
        return [[0] * N for _ in range(N)]
    a = r.rasterize(k.Point(0, 0), k.Vector(STEP, STEP), N, N)
    assert sum(map(sum, a)) == r.area()
    return a


def windows(a, b):
    for j in range(N - 1):
        for i in range(N - 1):
            area = sum(z[y][x] for z in (a, b) for x in (i, i + 1) for y in (j, j + 1))
            yield i * 50, j * 50, area / (4 * STEP**2)


def main():
    gds, out = map(Path, sys.argv[1:])
    assert not out.exists()
    l = k.Layout()
    l.read(str(gds))
    top = l.top_cell()
    assert top.name == "rv32_soc" and abs(l.dbu - 0.001) < 1e-10
    ds = k.DeepShapeStore()
    ds.threads = 2
    stats = {}

    def measure(layer, dt):
        idx = l.find_layer(layer, dt)
        if idx is None:
            assert dt == 2
            return grid(k.Region())
        r = k.Region(top.begin_shapes_rec(idx), ds).merged()
        assert not r.is_empty()
        return grid(r)

    for a in [103, 85, 84, 83, 82, 81]:
        assert l.find_layer(a, 8) is None
        name = "T4M2" if a == 103 else f"M{a - 80}"
        lo, hi = (0.20, 0.85) if a == 103 else (0.10, 0.80)
        values = list(windows(measure(a, 1), measure(a, 2)))
        assert len(values) == 529
        low = [p for p in values if p[2] < lo]
        high = [p for p in values if p[2] > hi]
        v = [p[2] for p in values]
        stats[name] = dict(
            minimum=min(v),
            maximum=max(v),
            below=len(low),
            above=len(high),
            windows=values,
        )
        print(name, min(v), max(v), len(low), len(high), flush=True)
    misses = sum(r["below"] + r["above"] for r in stats.values())
    result = dict(
        status="OPEN" if misses else "SCREEN_PASS",
        misses=misses,
        layers=stats,
        gds_sha256=digest(gds),
        script_sha256=digest(__file__),
        klayout=k.__version__,
        scope="1.2 mm square DEF block. 100 um windows at 50 um steps. Drawing plus disjoint dm. No extent backup, gradient or exclusion rules.",
    )
    out.write_text(json.dumps(result, indent=2) + "\n")
    return int(bool(misses))


if __name__ == "__main__":
    sys.exit(main())
