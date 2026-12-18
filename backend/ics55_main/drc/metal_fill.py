"""Insert detached dummy metal in the internal block, on dm datatypes only."""

import json
import os
import subprocess
import sys
from pathlib import Path

import klayout.db as k
from balance_fill import balance
from fill_boundary import interior
from spacing import digest

# GDS number, fill width, height, x/y pitch, drawing keepout (nm).
GRID = {
    103: (1000, 1000, 1405, 1405, 625),
    85: (220, 890, 475, 1145, 320),
    84: (1000, 1000, 1305, 1305, 3020),
    83: (890, 220, 1145, 475, 320),
    82: (220, 890, 475, 1145, 320),
}


def shapes(top, layer, purpose):
    index = top.layout().find_layer(layer, purpose)
    if index is None:
        return k.Region()
    return k.Region(top.begin_shapes_rec(index))


def main():
    gds, def_file, out = map(Path, sys.argv[1:])
    assert __debug__ and not out.exists()
    solver = Path(os.environ["YOSYS"]).with_name("z3").resolve(strict=True)
    executable = solver.parent.parent / "libexec/z3"
    tools = [solver, executable] if executable.is_file() else [solver]
    version = subprocess.check_output([solver, "--version"], text=True).strip()
    tool_hashes = {str(p): digest(p) for p in tools}
    records = out.with_suffix(".solver")
    records.mkdir()
    l = k.Layout()
    l.read(str(gds))
    top = l.top_cell()
    assert (
        top.name == "rv32_soc"
        and abs(l.dbu - 0.001) < 1e-10
        and k.__version__ == "0.30.14"
    )
    for marker in [(140, 1), (292, 12), (302, 12), (355, 12), (359, 12)]:
        assert shapes(top, *marker).is_empty(), marker
    boundary = interior(def_file, 2520)
    metrics = {}
    selection = {}
    for layer, (width, height, px, py, distance) in GRID.items():
        assert shapes(top, layer, 2).is_empty()
        allowed = boundary - shapes(top, layer, 3).sized(2020)
        # Clip before sizing to avoid flattening dense memory bitcell geometry.
        metal = shapes(top, layer, 1) & allowed.sized(distance + 100)
        base = allowed
        allowed = base - metal.sized(distance)
        tile = l.create_cell(f"PV_DM_{layer}")
        tile.shapes(l.layer(layer, 2)).insert(k.Box(0, 0, width, height))
        top.fill_region(
            allowed,
            tile.cell_index(),
            tile.bbox(),
            k.Vector(px, 0),
            k.Vector(0, py),
            k.Point(710, 710) if layer == 103 else k.Point(0, 0),
        )
        if layer == 84:
            # Place small rectangles in the vertical and horizontal gaps.
            for suffix, x, y in [("V", 220, 890), ("H", 890, 220)]:
                gap = base - metal.sized(305) - shapes(top, layer, 2).sized(305)
                tile = l.create_cell("PV_DM_84_" + suffix)
                tile.shapes(l.layer(layer, 2)).insert(k.Box(0, 0, x, y))
                top.fill_region(
                    gap,
                    tile.cell_index(),
                    tile.bbox(),
                    k.Vector(x + 255, 0),
                    k.Vector(0, y + 255),
                    k.Point(0, 0),
                )
        result = balance(top, layer, solver, records)
        selection[layer] = result
        n = shapes(top, layer, 2).size()
        assert n
        metrics[layer] = n
        print("DM", layer, n, result["status"], flush=True)
    opts = k.SaveLayoutOptions()
    opts.gds2_write_timestamps = False
    opts.gds2_max_cellname_length = 128
    l.write(str(out), opts)
    assert tool_hashes == {str(p): digest(p) for p in tools}
    record = {
        "input": digest(gds),
        "def_sha256": digest(def_file),
        "output": digest(out),
        "script": digest(__file__),
        "modules": {
            name: digest(Path(__file__).with_name(name))
            for name in ("balance_fill.py", "pack_m4.py", "fill_boundary.py")
        },
        "selection": selection,
        "solver": {
            "version": version,
            "inputs": tool_hashes,
            "outputs": {
                str(p.relative_to(records)): digest(p)
                for p in sorted(records.glob("*/*"))
            },
        },
        "tiles": metrics,
        "klayout": k.__version__,
    }
    out.with_suffix(".fill.json").write_text(json.dumps(record, indent=2) + "\n")


if __name__ == "__main__":
    main()
