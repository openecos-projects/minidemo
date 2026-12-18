"""Hierarchical GDS geometry checks for an ICS55 9TSVT internal block.

Conservative screens only. Calibre TVF rules are not executed by KLayout.
"""

import json
import sys
import time
from pathlib import Path

import klayout.db as k
from spacing import digest

METALS = [81, 82, 83, 84, 85, 103]
WIDTH = [90, 100, 100, 100, 100, 400]
AREA = [42000, 52000, 52000, 52000, 52000, 400000]


def small(region, limit):
    return region.with_area(0, limit, False)


def main():
    gds, out = map(Path, sys.argv[1:])
    out.mkdir(exist_ok=False)
    layout = k.Layout()
    layout.read(str(gds))
    top = layout.top_cell()
    assert top.name == "rv32_soc" and abs(layout.dbu - 0.001) < 1e-10
    ds = k.DeepShapeStore()
    ds.threads = 2
    start = time.time()

    def region(layer, datatype=1):
        idx = layout.find_layer(layer, datatype)
        assert idx is not None, (layer, datatype)
        return k.Region(top.begin_shapes_rec(idx), ds)

    results = {}
    prev = None

    def check(name, shapes):
        n = shapes.size()
        print(round(time.time() - start, 1), name, n, flush=True)
        if n:
            with (out / (name + ".txt")).open("x") as f:
                for i, s in enumerate(shapes.each()):
                    if i >= 20000:
                        break
                    print(s, file=f)
        results[name] = n
        (out / "counts.json").write_text(json.dumps(results, indent=2) + "\n")

    sram = region(171, 12)
    assert not sram.is_empty()
    for i, layer in enumerate(METALS):
        m = region(layer)
        assert not m.is_empty()
        name = "M" + str(i + 1) if i < 5 else "T4M2"
        print(name, "raw", m.size(), flush=True)
        a = small(m, AREA[i])
        if i <= 1:
            print(name, "all small polygons before SRAMALL", a.size(), flush=True)
            a = a.not_inside(sram)
        check(name + "_min_area", a)
        check(name + "_small_holes", small(m.holes(), 600000 if i == 5 else 180000))
        check(name + "_width", m.width_check(WIDTH[i]))
        sp = m.space_check(WIDTH[i])
        if i <= 1:
            print(name, "spacing before SRAMALL", sp.size(), flush=True)
            sp = sp.polygons(1).not_inside(sram)
        check(name + "_spacing", sp)
        if i:
            v = region(90 + i if i < 5 else 113)
            assert not v.is_empty()
            via = "V" + str(i) if i < 5 else "T4V2"
            size = 90 if i < 5 else 360
            check(
                via + "_cut_size",
                v.non_rectangles()
                + v.with_bbox_width(size, True)
                + v.with_bbox_height(size, True),
            )
            check(via + "_spacing", v.space_check(110 if i < 5 else 340))
            check(via + "_outside_lower", v - prev)
            check(via + "_outside_upper", v - m)
            check(via + "_min_upper_enclosure", v.sized(5 if i < 5 else 20) - m)
            if i == 5:
                check(via + "_min_lower_enclosure", v.sized(10) - prev)
        prev = m
    record = {
        "counts": results,
        "gds_sha256": digest(gds),
        "script_sha256": digest(__file__),
        "klayout": k.__version__,
        "scope": "Hierarchical geometry subset. No Calibre, connectivity or density signoff.",
        "status": "OPEN" if any(results.values()) else "SCREEN_PASS",
    }
    (out / "results.json").write_text(json.dumps(record, indent=2) + "\n")
    print(record["status"])
    return int(any(results.values()))


if __name__ == "__main__":
    sys.exit(main())
