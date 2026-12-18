"""Merge the routed DEF with unmodified macro layouts, including custom access vias."""

import json
import os
import sys
from collections import Counter
from pathlib import Path

import klayout.db as k
from spacing import digest

ROOT = Path(__file__).resolve().parents[3]
PDK = Path(os.environ["ICS55_PDK_ROOT"]).resolve()
STD = PDK / "IP/STD_cell/ICsprout55_SC9T_BASIC_SVT/gds/ICsprout55_9TSVT_basic.gds"
MAP = PDK / "techfile/icsprout55.layermap"
DECK = PDK / "pv/DRC/ICsprout_CalDRC_55LLULP1233_REV1_0_OS.drc"
LAYERS = {
    "MET1": 81,
    "MET2": 82,
    "MET3": 83,
    "MET4": 84,
    "MET5": 85,
    "T4M2": 103,
    "VIA1": 91,
    "VIA2": 92,
    "VIA3": 93,
    "VIA4": 94,
    "T4V2": 113,
}
SRAM = "ics55_ecos_sram_512x32_m4_vt2_ports"
ROM = "ics55_ecos_rom_1024x32_m8_b1_vt1_ports"


def main():
    source, tech, out = map(lambda s: Path(s).resolve(), sys.argv[1:])
    assert not out.exists() and out.suffix == ".gds"
    lefs = [tech] + [tech.with_name(f"{tech.stem}_{n}.lef") for n in (1, 2, 3)]
    macros = [
        STD,
        ROOT / "lib/sram" / SRAM / (SRAM + ".gds"),
        ROOT / "lib/rom" / ROM / (ROM + ".gds"),
    ]
    inputs = {
        str(f): digest(f)
        for f in [
            *lefs,
            *macros,
            MAP,
            DECK,
            source,
            Path(__file__),
            Path(__file__).with_name("spacing.py"),
        ]
    }
    assert "VIA PDK_VIA1_HV " in tech.read_text()
    cfg = k.LEFDEFReaderConfiguration()
    cfg.read_lef_with_def = False
    cfg.lef_files = list(map(str, lefs))
    cfg.macro_resolution_mode = 2
    cfg.macro_layout_files = list(map(str, macros))
    for name in [
        "blockages",
        "cell_outlines",
        "obstructions",
        "placement_blockages",
        "regions",
        "lef_pins",
        "lef_labels",
    ]:
        setattr(cfg, "produce_" + name, False)
    cfg.pins_datatype = cfg.routing_datatype = cfg.via_geometry_datatype = (
        cfg.labels_datatype
    ) = 0
    cfg.pins_suffix = ""
    cfg.net_property_name = cfg.instance_property_name = cfg.pin_property_name = None
    cfg.create_other_layers = True
    mapped = set()
    for n, line in enumerate(MAP.read_text().splitlines()):
        v = line.split()
        if len(v) != 4:
            continue
        key, kind, layer, dt = v
        if kind == "drawing" and key in LAYERS:
            assert int(layer) == LAYERS[key] and dt == "1"
            mapped.add(key)
            cfg.layer_map.map(f"{key} : {layer}/{dt}", n)
        if kind == "text" and key in ("MET3", "MET4"):
            cfg.layer_map.map(f"{key}.LABEL : {layer}/{dt}", n)
    assert set(LAYERS) == mapped
    opts = k.LoadLayoutOptions()
    opts.lefdef_config = cfg
    layout = k.Layout()
    layout.read(str(source), opts)
    top = layout.top_cell()
    assert top.name == "rv32_soc" and abs(layout.dbu - 0.001) < 1e-10
    # A block outline is intentionally not emitted as chip or scribe geometry.
    opts = k.SaveLayoutOptions()
    opts.gds2_write_timestamps = False
    opts.gds2_max_cellname_length = 128
    opts.select_cell(top.cell_index())
    layout.write(str(out), opts)
    check = k.Layout()
    check.read(str(out))
    top = check.top_cell()
    assert top.name == "rv32_soc" and abs(check.dbu - 0.001) < 1e-10
    assert not any(c.is_ghost_cell() for c in check.each_cell())
    # Blank compiler bit cells are present in the source ROM hierarchy.
    original = k.Layout()
    original.read(str(macros[2]))
    blanks = {c.name for c in original.each_cell() if c.is_empty()}
    assert {c.name for c in check.each_cell() if c.is_empty()} == blanks
    assert not any(a.cell.is_empty() for a in top.each_inst())
    seen = Counter()
    for a in top.each_inst():
        if a.cell.name.startswith("VIA_"):
            continue
        assert a.trans.angle == 0 and not a.is_regular_array()
        seen[a.cell.name, a.trans.disp.x, a.trans.disp.y, a.trans.is_mirror()] += 1
    wanted = Counter()
    active = False
    for line in source.open():
        if line.startswith("COMPONENTS "):
            active = True
            count = int(line.split()[1])
        elif line.startswith("END COMPONENTS"):
            break
        elif active:
            s = line.split()
            assert s[-2] in ("FS", "N")
            wanted[
                s[2],
                int(s[-5]),
                int(s[-4]) + (1800 if s[-2] == "FS" else 0),
                s[-2] == "FS",
            ] += 1
    assert wanted == seen and sum(seen.values()) == count
    assert sum(n for (name, *_), n in seen.items() if name == SRAM) == 32
    assert sum(n for (name, *_), n in seen.items() if name == ROM) == 1
    assert all(
        not top.shapes(check.layer(a, 1)).is_empty() for a in (81, 82, 83, 84, 85, 103)
    )
    assert sum(top.shapes(check.layer(a, 6)).size() for a in (83, 84)) == 37
    assert all(digest(p) == h for p, h in inputs.items())
    info = {
        "inputs": inputs,
        "klayout": k.__version__,
        "sha256": digest(out),
        "rom_empty_children": sorted(blanks),
        "instances": count,
        "top": top.name,
        "scope": "Internal block, no die seal, IO ring or complete power distribution.",
    }
    out.with_suffix(".stream.json").write_text(json.dumps(info, indent=2) + "\n")
    print("STREAM_CHECK", top.name, count, info["sha256"])


if __name__ == "__main__":
    main()
