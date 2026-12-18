"""Independently reload the streamed layout and check the added metal."""

import json
import sys
from pathlib import Path

import klayout.db as k
from fill_boundary import interior
from spacing import digest


def compare(original, layout, indices):
    layout.delete_cells(indices)
    for layer in list(layout.layer_indexes()):
        if layout.get_info(layer).datatype == 2:
            layout.delete_layer(layer)
    assert k.LayoutDiff().compare(original, layout, 0, 0), "non-fill layout changed"


def main():
    source, gds, def_file, out = map(Path, sys.argv[1:])
    assert not out.exists()
    original = k.Layout()
    original.read(str(source))
    assert all(x.datatype != 2 for x in original.layer_infos())
    layout = k.Layout()
    layout.read(str(gds))
    top = layout.top_cell()
    assert top.name == "rv32_soc" and abs(layout.dbu - 0.001) < 1e-10
    assert {x.layer for x in layout.layer_infos() if x.datatype == 2} == {
        82,
        83,
        84,
        85,
        103,
    }

    def region(n, dt):
        idx = layout.find_layer(n, dt)
        if idx is None:
            return k.Region()
        return k.Region(top.begin_shapes_rec(idx))

    edge = interior(def_file, 2500)
    for key in [(140, 1), (292, 12), (302, 12), (355, 12), (359, 12)]:
        assert region(*key).is_empty()
    cells = []
    counts = {}
    for layer in [103, 85, 84, 83, 82]:
        name = f"PV_DM_{layer}"
        large = k.Region()
        small = k.Region()
        for suffix in ["", "_V", "_H"] if layer == 84 else [""]:
            cell = layout.cell(name + suffix)
            assert cell and original.cell(name + suffix) is None
            assert cell.child_instances() == 0
            assert sum(cell.shapes(idx).size() for idx in layout.layer_indexes()) == 1
            box = next(cell.shapes(layout.layer(layer, 2)).each())
            assert box.is_box()
            big = layer == 103 or (layer == 84 and not suffix)
            assert sorted([box.box.width(), box.box.height()]) == (
                [1000, 1000] if big else [220, 890]
            )
            cells.append(cell.cell_index())
        dm = region(layer, 2)
        counts[layer] = dm.size()
        assert counts[layer] > 0
        dm.merged_semantics = False
        assert dm.non_rectangles().is_empty()
        large = dm.with_area(1000000, 1000001, False)
        small = dm.with_area(195800, 195801, False)
        assert large.size() + small.size() == dm.size()
        dm.merged_semantics = True
        assert dm.area() == large.size() * 1000000 + small.size() * 195800
        assert (dm - edge).is_empty(), name
        assert (dm & region(layer, 3).sized(2000)).is_empty(), name
        assert dm.space_check(400 if layer == 103 else 250).is_empty(), name
        if layer == 84:
            assert large.size() and small.size()
            assert large.space_check(300).is_empty()
            assert (large.sized(300) & small).is_empty()
        else:
            assert (small if layer == 103 else large).is_empty()
        metal = region(layer, 1)
        assert (large.sized(600 if layer == 103 else 3000) & metal).is_empty(), name
        assert (small.sized(300) & metal).is_empty(), name
        print("DM_CHECK", name, counts[layer], flush=True)
    compare(original, layout, cells)
    print("NON_FILL_UNCHANGED", flush=True)
    result = dict(
        status="SCREEN_PASS",
        input=digest(source),
        def_sha256=digest(def_file),
        output=digest(gds),
        counts=counts,
        script=digest(__file__),
        klayout=k.__version__,
    )
    out.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
