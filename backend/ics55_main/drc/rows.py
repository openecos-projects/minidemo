"""Pack physical-only well contacts and row fillers without shifting logic."""

import json
import re
import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from pathlib import Path


def read(def_file, lef):
    widths = {
        n: round(float(x) * 5)
        for n, x in re.findall(
            r"MACRO (\S+)\s+CLASS[^;]+;\s+SIZE (\S+) BY", lef.read_text()
        )
    }
    assert widths["TAPX1_9TSVT"] == 5
    for n in [1, 2, 4, 8, 16, 32]:
        assert widths[f"FILL{n}_9TSVT"] == n
    rows = []
    cells = defaultdict(list)
    expected = 0
    with def_file.open() as source:
        lines = source.readlines()
    assert "UNITS DISTANCE MICRONS 1000 ;\n" in lines
    assert "DIEAREA ( 0 0 ) ( 1200000 1200000 ) ;\n" in lines, "Unsupported block extent"
    for line in lines:
        if line.startswith("ROW "):
            s = line.split()
            y = int(s[4])
            x = int(s[3])
            assert (
                int(s[11]) == 200 and int(s[9]) == 1 and x % 200 == 0 and y % 1800 == 0
            )
            assert s[5] == ("N" if y % 3600 == 0 else "FS")
            rows.append((y, x // 200, int(s[7]), s[5]))
        elif "+ PLACED (" in line:
            s = line.split()
            assert int(s[-5]) % 200 == 0
            x = int(s[-5]) // 200
            y = int(s[-4])
            cells[y].append((x, x + widths[s[2]], s[-2]))
            expected += 1
        elif line.startswith("END COMPONENTS"):
            break
    used = 0
    for y, x, w, orient in sorted(rows):
        z = x
        stop = x + w
        gaps = []
        for a, b, o in sorted(cells[y] + [(stop, stop, orient)]):
            if a < x or a > stop:
                continue
            assert a >= z and b <= stop and o == orient
            if a > z:
                gaps.append((z, a))
            z = b
            used += b > a
        yield y, x, stop, orient, gaps
    assert used == expected > 0


def contacts(x, stop, gaps):
    # Each tap consumes five sites. Cover both row ends and every
    # intervening position, leaving margin for the well pickup offsets.
    avail = [t for a, b in gaps for t in range(a, b - 4)]
    bound = 150
    result = []
    left = x
    while left < stop:
        j = bisect_right(avail, left + bound - 3) - 1
        assert j >= 0
        pos = avail[j]
        assert not result or pos >= result[-1] + 5
        result.append(pos)
        left = pos + 2 + bound
    centers = [a + 2.5 for a in result]
    radius = max(
        [centers[0] - x, stop - centers[-1]]
        + [(b - a) / 2 for a, b in zip(centers, centers[1:])]
    )
    assert radius <= bound
    return result, radius


def fill(start, end):
    while start < end:
        n = 1 << min(5, (end - start).bit_length() - 1)
        yield start, f"FILL{n}_9TSVT"
        start += n


def main():
    source, lef, out = map(Path, sys.argv[1:])
    count = Counter()
    radii = []
    sites = 0
    with (out / "placements.txt").open("x") as f:
        for y, x, end, ori, gaps in read(source, lef):
            taps, radius = contacts(x, end, gaps)
            radii.append(radius / 5)
            for lo, hi in gaps:
                sites += hi - lo
                inside = taps[bisect_left(taps, lo) : bisect_left(taps, hi)]
                spans = []
                for t in inside:
                    spans.extend(fill(lo, t))
                    spans.append((t, "TAPX1_9TSVT"))
                    lo = t + 5
                spans.extend(fill(lo, hi))
                for start, m in spans:
                    assert start < hi
                    count[m] += 1
                    print(m, start * 200, y, "R0" if ori == "N" else "MX", file=f)
    assert (
        sum(
            int(re.search(r"FILL(\d+)", m)[1]) * n if m.startswith("FILL") else 5 * n
            for m, n in count.items()
        )
        == sites
    )
    summary = dict(
        added=dict(count),
        rows=len(radii),
        sites=sites,
        worst_horizontal_distance_to_tap_center_um=max(radii),
    )
    (out / "rows.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(summary)


if __name__ == "__main__":
    main()
