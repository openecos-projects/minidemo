"""Select whole dummy-metal tiles against both measured gradient grids."""

from collections import defaultdict
from fractions import Fraction
import re
import subprocess

import klayout.db as k
from density import N, STEP, grid, windows
from gradient import differences
from pack_m4 import repack

LAYER = {82: "M2", 83: "M3", 84: "M4", 85: "M5", 103: "T4M2"}
POINTS = [(i, j) for j in range(N - 1) for i in range(N - 1)]
POINTSET = set(POINTS)
WINDOW = 4 * STEP**2
# Leave 0.1 percentage point for whole-tile rounding (up to three
# rectangle types per bin, eight bins in an adjacent-window comparison).
MARGIN = WINDOW // 1000


def measure(top, number, purpose):
    idx = top.layout().find_layer(number, purpose)
    assert idx is not None
    store = k.DeepShapeStore()
    store.threads = 2
    r = k.Region(top.begin_shapes_rec(idx), store).merged()
    return grid(r)


def stats(drawing, dummy, lo, hi):
    sample = list(windows(drawing, dummy))
    deltas = {str(p): [r[-1] for r in differences(sample, p)] for p in (50, 100)}
    values = [v for x, y, v in sample]
    result = {
        "density": [min(values), max(values)],
        "bad_density": sum(v < lo or v > hi for v in values),
        "grids": {
            p: {"worst": max(d), "flagged": sum(v > 0.2 + 1e-12 for v in d)}
            for p, d in deltas.items()
        },
    }
    result["screen_clean"] = not result["bad_density"] and not any(
        r["flagged"] for r in result["grids"].values()
    )
    return result


def cold_windows(drawing, dummy, attempted=()):
    """Locate windows where even keeping all cold-side tiles is insufficient."""

    def cells(i, j):
        return {(i + dx, j + dy) for dx in range(2) for dy in range(2)}

    def area(values, points):
        return sum(values[y][x] for x, y in points)

    worst = {}
    # Prioritize 100 um steps. Repacking those complete cold windows also
    # improves overlapping 50 um pairs. Recalculate the latter afterwards.
    for step in (2, 1):
        for i, j in POINTS:
            if i % step or j % step:
                continue
            for x, y in ((i + step, j), (i, j + step)):
                if (x, y) not in POINTSET:
                    continue
                left, right = cells(i, j), cells(x, y)
                for hot, cold, point in ((left, right, (x, y)), (right, left, (i, j))):
                    need = (
                        area(drawing, hot)
                        - area(drawing, cold)
                        - area(dummy, cold - hot)
                    )
                    if point not in attempted and need > WINDOW // 5 - MARGIN:
                        worst[point] = max(need, worst.get(point, 0))
        if worst:
            break
    return sorted(worst, key=lambda p: (-worst[p], p))


def exact_model(drawing, crossing, available, lo, hi):
    text = ["(set-logic QF_LRA)", "(set-option :timeout 90000)"]
    names = []
    for j in range(N):
        for i in range(N):
            name = f"f_{i}_{j}"
            names.append(name)
            text.extend(
                (
                    f"(declare-const {name} Real)",
                    f"(assert (and (<= 0 {name}) (<= {name} {available[j][i]})))",
                )
            )
    for i, j in POINTS:
        points = [(x, y) for y in (j, j + 1) for x in (i, i + 1)]
        fixed = sum(drawing[y][x] + crossing[y][x] for x, y in points)
        var = " ".join(f"f_{x}_{y}" for x, y in points)
        w = f"w_{i}_{j}"
        text += [
            f"(define-fun {w} () Real (+ {fixed} {var}))",
            f"(assert (and (<= {lo*WINDOW//100+MARGIN} {w}) (<= {w} {hi*WINDOW//100-MARGIN})))",
        ]
    for step in (1, 2):
        for i, j in POINTS:
            if i % step or j % step:
                continue
            for x, y in ((i + step, j), (i, j + step)):
                if (x, y) in POINTSET:
                    a, b = f"w_{i}_{j}", f"w_{x}_{y}"
                    limit = WINDOW // 5 - MARGIN
                    text.append(
                        f"(assert (and (<= (- {a} {b}) {limit}) (<= (- {b} {a}) {limit})))"
                    )
    return text, names


def run_solver(solver, folder, drawing, crossing, available, lo, hi):
    text, names = exact_model(drawing, crossing, available, lo, hi)
    test = "\n".join([*text, "(check-sat)"]) + "\n"
    model_path = folder / "model.smt2"
    model_path.write_text(test)
    run = subprocess.run(
        [solver, model_path], capture_output=True, text=True, check=True
    )
    (folder / "status.log").write_text(run.stdout + run.stderr)
    status = run.stdout.strip()
    assert status in {"sat", "unsat", "unknown"}, status
    if status != "sat":
        return status, None
    query = folder / "assignment.smt2"
    query.write_text(test + f"(get-value ({' '.join(names)}))\n")
    run = subprocess.run([solver, query], capture_output=True, text=True, check=True)
    (folder / "assignment.log").write_text(run.stdout + run.stderr)
    assert run.stdout.splitlines()[0] == "sat"
    budgets = {}
    for name, value in re.findall(
        r"\((f_\d+_\d+) ((?:\(/ [\d.]+ [\d.]+\))|(?:[\d.]+))\)", run.stdout
    ):
        if value.startswith("(/ "):
            a, b = value[3:-1].split()
            budgets[name] = Fraction(a) / Fraction(b)
        else:
            budgets[name] = Fraction(value)
    assert set(budgets) == set(names)
    return status, budgets


def split(top, number):
    groups = defaultdict(lambda: defaultdict(list))
    crossing = [[0] * N for _ in range(N)]
    border = []
    unit = {}
    prefix = f"PV_DM_{number}"
    instances = [
        a
        for a in top.each_inst()
        if a.cell.name == prefix or a.cell.name.startswith(prefix + "_")
    ]
    assert instances
    for inst in instances:
        key = inst.cell_index
        b = inst.cell.bbox()
        assert b.left == b.bottom == 0 and (b.width(), b.height()) in {
            (1000, 1000),
            (220, 890),
            (890, 220),
        }
        w, h = b.width(), b.height()
        unit[key] = w * h
        for t in inst.cell_inst.each_trans():
            assert t.angle == 0 and not t.is_mirror()
            x, y = t.disp.x, t.disp.y
            i, j = x // STEP, y // STEP
            if (x + w - 1) // STEP == i and (y + h - 1) // STEP == j:
                groups[i, j][key].append((x, y))
            else:
                border.append((key, x, y))
                for jj in range(j, (y + h - 1) // STEP + 1):
                    for ii in range(i, (x + w - 1) // STEP + 1):
                        crossing[jj][ii] += (
                            min(x + w, (ii + 1) * STEP) - max(x, ii * STEP)
                        ) * (min(y + h, (jj + 1) * STEP) - max(y, jj * STEP))
    available = [
        [sum(unit[q] * len(v) for q, v in groups[i, j].items()) for i in range(N)]
        for j in range(N)
    ]
    return instances, groups, border, unit, crossing, available


def balance(top, number, solver, directory):
    name = LAYER[number]
    low, high = (20, 85) if number == 103 else (10, 80)
    drawing = measure(top, number, 1)
    dummy = measure(top, number, 2)
    before = stats(drawing, dummy, low / 100, high / 100)
    result = {"before": before}
    if before["screen_clean"]:
        return dict(result, status="UNCHANGED_CLEAN")
    if number == 84:
        result["packing"] = []
        attempted = set()
        while True:
            pending = cold_windows(drawing, dummy, attempted)
            if not pending:
                break
            point = pending[0]
            attempted.add(point)
            action = repack(top.layout(), point[0] * STEP, point[1] * STEP)
            result["packing"].append(action)
            if action["status"] == "REPACKED":
                dummy = measure(top, number, 2)
            print("M4_PACK", action, flush=True)
    instances, groups, border, unit, crossing, available = split(top, number)
    assert all(
        dummy[j][i] == crossing[j][i] + available[j][i]
        for j in range(N)
        for i in range(N)
    )
    folder = directory / name
    folder.mkdir()
    status, budgets = run_solver(
        solver, folder, drawing, crossing, available, low, high
    )
    if status != "sat":
        return dict(
            result,
            status=f"OPEN_{status.upper()}",
            after=stats(drawing, dummy, low / 100, high / 100),
        )
    placements = list(border)
    expected = [row.copy() for row in crossing]
    for j in range(N):
        for i in range(N):
            budget = budgets[f"f_{i}_{j}"]
            capacity = available[j][i]
            assert 0 <= budget <= capacity
            ratio = budget / capacity if capacity else Fraction(0)
            for key, group in sorted(groups[i, j].items()):
                ordered = sorted(group, key=lambda p: (p[1], p[0]))
                count = round(len(group) * ratio)
                assert 0 <= count <= len(ordered)
                for n in range(count):
                    x, y = ordered[(2 * n + 1) * len(ordered) // (2 * count)]
                    placements.append((key, x, y))
                expected[j][i] += count * unit[key]
    after = stats(drawing, expected, low / 100, high / 100)
    if not after["screen_clean"]:
        return dict(result, status="OPEN_ROUNDING", rounded=after)
    for inst in instances:
        inst.delete()
    for key, x, y in placements:
        top.insert(k.CellInstArray(key, k.Trans(x, y)))
    assert measure(top, number, 2) == expected
    return dict(result, status="BALANCED", after=after, retained_tiles=len(placements))
