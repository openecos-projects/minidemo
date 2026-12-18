"""Flag absolute density jumps on two grids. This is a D_3 proxy only."""

import json
import sys
from pathlib import Path

if __package__:
    from .spacing import digest
else:
    from spacing import digest


def differences(rows, pitch):
    m = {(x, y): v for x, y, v in rows if x % pitch == 0 and y % pitch == 0}
    assert len(m) == (1100 // pitch + 1) ** 2
    for (x, y), v in m.items():
        for i, j in [(pitch, 0), (0, pitch)]:
            if (x + i, y + j) in m:
                yield [x, y, x + i, y + j, abs(v - m[x + i, y + j])]


def main():
    source, out = map(Path, sys.argv[1:])
    data = json.loads(source.read_text())
    assert not out.exists() and len(data["layers"]) == 6
    reports = {}
    total = 0
    for pitch in (50, 100):
        stats = {}
        for layer, record in data["layers"].items():
            pairs = list(differences(record["windows"], pitch))
            assert len(pairs) == (1012 if pitch == 50 else 264)
            flagged = [p for p in pairs if p[-1] > 0.2 + 1e-12]
            peak = max(p[-1] for p in pairs)
            stats[layer] = dict(
                tested=len(pairs), flagged=len(flagged), worst=peak, pairs=flagged
            )
            total += len(flagged)
            print(pitch, layer, len(pairs), len(flagged), round(peak, 6))
        reports[pitch] = stats
    result = dict(
        status="OPEN" if total else "SCREEN_PASS",
        grids=reports,
        gds_sha256=data["gds_sha256"],
        input_sha256=digest(source),
        script_sha256=digest(__file__),
        scope="Adjacent horizontal and vertical windows at 50 or 100 um pitch from DEF origin. The grids overlap. No TVF gradient or exclusion semantics.",
    )
    out.write_text(json.dumps(result, indent=2) + "\n")
    return int(bool(total))


if __name__ == "__main__":
    sys.exit(main())
