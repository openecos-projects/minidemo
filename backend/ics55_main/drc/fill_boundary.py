"""Read the fixed internal screen boundary from the routed DEF."""

import re

import klayout.db as k


def interior(def_file, inset_nm):
    with def_file.open() as stream:
        units = []
        bounds = []
        for line in stream:
            if line.startswith("UNITS "):
                units.append(line.strip())
            elif line.startswith("DIEAREA "):
                bounds.append(line.strip())
            elif line.startswith("ROW ") or line.startswith("COMPONENTS "):
                break
    assert units == ["UNITS DISTANCE MICRONS 1000 ;"], units
    assert len(bounds) == 1, bounds
    match = re.fullmatch(
        r"DIEAREA +\( (\d+) (\d+) \) +\( (\d+) (\d+) \) +;", bounds[0]
    )
    assert match, bounds
    box = tuple(map(int, match.groups()))
    assert box == (0, 0, 1200000, 1200000), "DEF must match the internal density grid"
    return k.Region(k.Box(*box)).sized(-inset_nm)
