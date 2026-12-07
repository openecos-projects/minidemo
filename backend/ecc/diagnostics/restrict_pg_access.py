#!/usr/bin/env python3
"""Create a conservative SRAM PG access LEF; retain original obstructions.

Run with ECC's bundled Python/KLayout. This only restricts legal access choices;
it does not edit macro GDS, Liberty, signal pins, or the original vendor LEF.
"""
import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import sys


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('lef', type=Path)
    p.add_argument('--gds', type=Path, required=True)
    p.add_argument('--layermap', type=Path, required=True)
    p.add_argument('--klayout-root', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--block-removed-metal', action='store_true',
                   help='Preserve lower-layer PG metal as additional routing obstructions')
    args = p.parse_args()
    sys.path.insert(0, str(args.klayout_root.resolve()))
    import klayout.db as db
    text = args.lef.read_text()
    master = re.search(r'^MACRO (\S+)', text, re.M)[1]
    layer_map = [line.split() for line in args.layermap.read_text().splitlines()]
    matches = [v for v in layer_map if len(v) == 4 and v[:2] == ['MET4', 'drawing']]
    if len(matches) != 1:
        raise ValueError('expected one MET4 drawing mapping')
    layer, datatype = map(int, matches[0][2:])
    layout = db.Layout(); layout.read(str(args.gds))
    top = layout.cell(master)
    if top is None:
        raise ValueError('GDS master does not match LEF')
    index = layout.find_layer(layer, datatype)
    if index is None:
        raise ValueError('GDS lacks MET4')
    metal = db.Region(top.begin_shapes_rec(index)).merged()
    counts = {}
    removed_metal = {'MET1': [], 'MET2': [], 'MET3': []}
    output = text
    for pin in ('VDD', 'VSS'):
        pattern = r'(?m)^PIN ' + pin + r'\n(.*?)^END ' + pin + r'\n'
        blocks = list(re.finditer(pattern, output, re.S))
        if len(blocks) != 1:
            raise ValueError(f'expected one {pin} pin')
        block = blocks[0].group(0)
        if block.count('  PORT\n') != 1:
            raise ValueError('expected a single PG PORT')
        layers = re.findall(r'    LAYER (\S+) ;\n(.*?)(?=    LAYER |  END\n)', block, re.S)
        if [v[0] for v in layers] != ['MET1', 'MET2', 'MET3', 'MET4']:
            raise ValueError('unreviewed PG layer structure')
        rectangles = re.findall(r'RECT\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*;', layers[-1][1])
        if not rectangles:
            raise ValueError('missing MET4 rectangles')
        for values in rectangles:
            box = db.Box(*(round(float(Decimal(v)) / layout.dbu) for v in values))
            if not (db.Region(box) - metal).is_empty():
                raise ValueError(f'{pin}: declared MET4 access is not covered by GDS metal')
        replacement = block
        for name, body in layers[:-1]:
            removed_metal[name].append(body)
            replacement = replacement.replace(f'    LAYER {name} ;\n' + body, '', 1)
        output = output[:blocks[0].start()] + replacement + output[blocks[0].end():]
        counts[pin] = {'retained_met4_rectangles': len(rectangles), 'gds_uncovered_area_dbu2': 0,
                       'removed_access_layers': ['MET1', 'MET2', 'MET3']}
    # All text outside the two PG pins, including every OBS, must be identical.
    strip_pg = lambda s: re.sub(r'(?ms)^PIN (VDD|VSS)\n.*?^END \1\n', '', s)
    if strip_pg(output) != strip_pg(text):
        raise ValueError('non-PG content changed')
    added_obstructions = ''
    if args.block_removed_metal:
        # A removed PG access shape is still real metal. Without this explicit
        # blockage, signal routing can violate its spacing despite unchanged
        # original OBS. Keep every original obstruction, then add a superset.
        obs = list(re.finditer(r'(?ms)^OBS\n.*?^END\n', output))
        if len(obs) != 1:
            raise ValueError('expected one original obstruction section')
        for name, bodies in removed_metal.items():
            spacing = re.findall(r'^  LAYER ' + name + r' SPACING ([\d.]+) ;$', obs[0][0], re.M)
            if len(spacing) != 1:
                raise ValueError('missing reviewed obstruction spacing: ' + name)
            added_obstructions += f'  LAYER {name} SPACING {spacing[0]} ;\n' + ''.join(bodies)
        end = obs[0].end() - len('END\n')
        output = output[:end] + added_obstructions + output[end:]
        if strip_pg(output).replace(added_obstructions, '', 1) != strip_pg(text):
            raise ValueError('content changed beyond PG access and added obstructions')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.write_text(output)
    record = {'scope': 'conservative PG routing access adapter; not a signoff verdict',
              'original_lef_sha256': sha(args.lef), 'original_gds_sha256': sha(args.gds),
              'layermap_sha256': sha(args.layermap), 'script_sha256': sha(Path(__file__)),
              'derived_lef_sha256': sha(args.output), 'master': master, 'pins': counts,
              'klayout_version': db.__version__, 'non_pg_content_identical': not args.block_removed_metal,
              'signal_pins_and_original_obstructions_identical': True,
              'removed_pg_metal_preserved_as_obstructions': args.block_removed_metal,
              'added_obstructions_sha256': hashlib.sha256(added_obstructions.encode()).hexdigest(),
              'added_obstruction_rectangles': {
                  name: sum(body.count('RECT ') for body in bodies) if args.block_removed_metal else 0
                  for name, bodies in removed_metal.items()},
              'final_review': 'Recheck routed DEF against original vendor LEF as an independent control.'}
    args.output.with_suffix('.audit.json').write_text(json.dumps(record, indent=2) + '\n')
    print(json.dumps(record, indent=2))


if __name__ == '__main__':
    main()
