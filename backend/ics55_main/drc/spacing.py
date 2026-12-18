"""Compare routed cut pairs in DEF and independently emitted GDS geometry (1 nm grid)."""

import collections
import hashlib
import itertools
import json
import sys
from pathlib import Path


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def pairs(points, cut=90, limit=130):
    # Each bucket is one via width plus the minimum space.
    bins = collections.defaultdict(list)
    span = cut + limit
    for (x, y), name in points.items():
        a, b = x // span, y // span
        for i, j in itertools.product(range(a - 1, a + 2), range(b - 1, b + 2)):
            for xx, yy, other in bins.get((i, j), ()):
                dx, dy = sorted((abs(x - xx), abs(y - yy)))
                if dx < cut and dy < span:
                    yield name, other, x, y, xx, yy, dy - cut
        bins[a, b].append((x, y, name))


def nets(path):
    layers = {key: {} for key in ("MET1", "MET2", "MET3", "MET4", "MET5")}
    occ = collections.Counter()
    wires = 0
    state = False
    for line in open(path):
        if line.startswith("NETS "):
            state = True
            continue
        if line.startswith("END NETS"):
            break
        if not state:
            continue
        if line.startswith("    - "):
            net = line.split()[1]
        if " ROUTED " in line:
            wires += 1
        if " ROUTED " not in line and " NEW " not in line:
            continue
        s = line.rstrip(" ;\n").split()
        if s[-1] == ")":
            continue
        assert s[-2] == ")" and s[-5] == "(", s
        key = int(s[-4]), int(s[-3])
        assert key not in layers[s[-6]], key
        layers[s[-6]][key] = net
        occ[(s[-1], *key)] += 1
    assert state and wires > 0 and any(occ.values()), wires
    return layers, occ, wires


def checks():
    assert list(pairs({(0, 0): "a", (220, 0): "b"})) == []
    assert len(list(pairs({(0, 0): "a", (219, 89): "b"}))) == 1
    assert not list(pairs({(0, 0): "a", (219, 90): "b"}))
    assert len(list(pairs({(0, 0): "a", (-200, 0): "a"}))) == 1


def main():
    checks()
    path, gds, out = map(Path, sys.argv[1:])
    import klayout.db as k

    layers, occ, wires = nets(path)
    l = k.Layout()
    l.read(str(gds))
    assert l.top_cell().name == "rv32_soc" and abs(l.dbu - 0.001) < 1e-10
    seen = collections.Counter()
    for a in l.top_cell().each_inst():
        if a.cell.name.startswith("VIA_"):
            assert (
                a.trans.angle == 0
                and not a.trans.is_mirror()
                and not a.is_regular_array()
            )
            seen[(a.cell.name[4:], a.trans.disp.x, a.trans.disp.y)] += 1
    assert occ == seen, (len(occ), len(seen))
    print("VIA_GDS_MATCH", len(seen))
    results = {}
    with (out / "close_pairs.tsv").open("x") as f:
        print(
            "layer",
            "net_a",
            "net_b",
            "x1",
            "y1",
            "x2",
            "y2",
            "space_nm",
            sep="\t",
            file=f,
        )
        for n, (layer, pts) in enumerate(layers.items(), 1):
            key = "VIA" + str(n) if n < 5 else "T4V2"
            row = {"cuts": len(pts), "same_net": 0, "different_net": 0}
            for p in pairs(pts, 90 if n < 5 else 360, 130 if n < 5 else 340):
                row["same_net" if p[0] == p[1] else "different_net"] += 1
                print(key, *p, sep="\t", file=f)
            print(key, row)
            results[key] = row
    failed = (
        any(row["different_net"] for row in results.values())
        or results["T4V2"]["same_net"] > 0
    )
    data = {
        "status": "OPEN" if failed else "SCREEN_PASS",
        "cuts": results,
        "wired_nets": wires,
        "def_sha256": digest(path),
        "gds_sha256": digest(gds),
        "program_sha256": digest(__file__),
        "scope": "Routed cuts with positive parallel overlap, V1 to V4 130 nm different nets, T4V2 340 nm. No extracted connectivity.",
    }
    (out / "spacing.json").write_text(json.dumps(data, indent=2) + "\n")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
