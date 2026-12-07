#!/usr/bin/env python3
"""Check hardened GDS counts, placements, master geometry and repair integrity.

Uses ECC's bundled KLayout to compare each instantiated master, layer by layer,
with the frozen GDS libraries. Compare placements/orientations with DEF and
preserve the native export's routing hierarchy when inspecting a repaired file.
This is not electrical GDS LVS, foundry DRC or package acceptance.
"""
import argparse
from collections import Counter
from decimal import Decimal
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import tomllib


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def integer_units(value, quantum):
    scaled = Decimal(value)/quantum
    if scaled != scaled.to_integral():
        raise ValueError('coordinate is not on the GDS grid: '+str(value))
    return int(scaled)


def placement_records(def_text, lef_paths, quantum, db):
    """DEF placements are lower-left coordinates after orientation."""
    sizes = {}
    for path in lef_paths:
        parts = re.split(r'(?m)^\s*MACRO\s+(\S+)\s*$', path.read_text())
        for name, body in zip(parts[1::2], parts[2::2]):
            body = re.split(r'(?m)^\s*END\s+'+re.escape(name)+r'\s*$', body, maxsplit=1)[0]
            size = re.search(r'\bSIZE\s+([\d.]+)\s+BY\s+([\d.]+)', body)
            origin = re.search(r'\bORIGIN\s+(-?[\d.]+)\s+(-?[\d.]+)', body)
            if name in sizes or not size:
                raise ValueError('ambiguous or missing LEF size: '+name)
            if origin and any(Decimal(v) for v in origin.groups()):
                raise ValueError('nonzero LEF origin needs a separate transform audit: '+name)
            sizes[name] = tuple(integer_units(v, quantum) for v in size.groups())
    units = Decimal(re.search(r'UNITS DISTANCE MICRONS\s+(\d+)', def_text)[1])
    section = re.search(r'\bCOMPONENTS\s+(\d+)\s*;(.*?)\bEND COMPONENTS', def_text, re.S)
    entries = re.findall(r'^\s*-\s+(\S+)\s+(\S+)(.*?);', section[2], re.S | re.M)
    if len(entries) != int(section[1]):
        raise ValueError('DEF placement parsing incomplete')
    result, orientations = Counter(), Counter()
    for instance, master, body in entries:
        pos = re.search(r'\+\s+(?:FIXED|PLACED|COVER)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\S+)', body)
        if not pos:
            raise ValueError('unplaced instance: '+instance)
        x, y = (integer_units(Decimal(v)/units, quantum) for v in pos.groups()[:2])
        w, h = sizes[master]
        orientation = pos[3]
        angle, mirror, dx, dy = {
            'N': (0, False, 0, 0), 'W': (1, False, h, 0),
            'S': (2, False, w, h), 'E': (3, False, 0, w),
            'FN': (2, True, w, 0), 'FS': (0, True, 0, h),
            'FW': (1, True, 0, 0), 'FE': (3, True, h, w),
        }[orientation]
        result[(master, str(db.Trans(angle, mirror, x+dx, y+dy)))] += 1
        orientations[orientation] += 1
    return result, orientations


def routing_records(layout, top):
    """Record serialized top/routing shapes and references, excluding master bodies."""
    result, pending = {}, [top]
    while pending:
        cell = pending.pop()
        if cell.name in result or cell.name.startswith('Master_'):
            continue
        shapes, instances = [], []
        for layer in layout.layer_indices():
            info = layout.get_info(layer)
            shapes.extend((info.layer, info.datatype, shape.to_s()) for shape in cell.shapes(layer).each())
        for inst in cell.each_inst():
            child = layout.cell(inst.cell_index)
            instances.append((child.name, str(inst.cplx_trans), str(inst.a), str(inst.b), inst.na, inst.nb))
            pending.append(child)
        payload = {'shapes': sorted(shapes), 'instances': sorted(instances)}
        result[cell.name] = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    p.add_argument('--workspace', required=True)
    p.add_argument('--tool-internal', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--gds-file', type=Path, help='Isolated candidate for a negative control')
    args = p.parse_args()
    project = args.project.resolve()
    ws = project/args.workspace
    manifest = project/'inputs.json'
    inputs = json.loads(manifest.read_text())
    design = tomllib.loads((project/'ecc.toml').read_text())['design']
    libraries = [Path(v) for v in inputs['view_sha256'] if v.endswith('.gds')]
    db_config = ws/'config/db_ecc.json'
    lef_paths = [Path(v) for v in json.loads(db_config.read_text())['INPUT']['lef_paths']]
    if not libraries:
        raise ValueError('no frozen source GDS libraries')
    for f in libraries+lef_paths:
        if sha(f) != inputs['view_sha256'][str(f)]:
            raise ValueError('frozen physical view changed: '+str(f))
    source_def = ws/'13_filler_ecc/output'/f'{design["name"]}_filler.def.gz'
    native_gds = ws/'22_harden_ecc/output'/f'{design["name"]}_harden.gds'
    gds = args.gds_file.resolve() if args.gds_file else native_gds
    text = gzip.open(source_def, 'rt').read()
    body = re.search(r'\bCOMPONENTS\s+(\d+)\s*;(.*?)\bEND COMPONENTS', text, re.S)
    if body is None:
        raise ValueError('missing DEF components')
    expected = Counter(re.findall(r'^\s*-\s+\S+\s+(\S+)', body[2], re.M))
    if sum(expected.values()) != int(body[1]):
        raise ValueError('incomplete DEF component parsing')
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(args.tool_internal.resolve()))
    import klayout.db as db

    layout, released = db.Layout(), db.Layout()
    layout.read(str(gds))
    for f in libraries:
        released.read(str(f))
    if not math.isclose(layout.dbu, released.dbu, rel_tol=1e-12):
        raise ValueError('different GDS database units; explicit conversion audit needed')
    tops = list(layout.top_cells())
    if len(tops) != 1 or tops[0].name != design['top']:
        raise ValueError('unexpected GDS top cells')
    actual = Counter()
    other_references = Counter()
    for inst in tops[0].each_inst():
        name = layout.cell(inst.cell_index).name
        if name.startswith('Master_'):
            actual[name.removeprefix('Master_')] += inst.size()
        else:
            other_references[name] += inst.size()
    errors = []
    if actual != expected:
        errors.append({'kind': 'component_count_mismatch', 'missing': dict(expected-actual),
                       'extra': dict(actual-expected)})
    quantum = Decimal(str(round(layout.dbu, 12)))
    expected_positions, orientations = placement_records(text, lef_paths, quantum, db)
    actual_positions = Counter()
    for inst in tops[0].each_inst():
        name = layout.cell(inst.cell_index).name
        if name.startswith('Master_'):
            if inst.cell_inst.is_complex():
                raise ValueError('complex master transform is not a DEF orientation')
            for transform in inst.cell_inst.each_trans():
                actual_positions[(name[7:], str(transform))] += 1
    if actual_positions != expected_positions:
        errors.append({'kind': 'placement_mismatch',
                       'missing': [[*key, n] for key, n in (expected_positions-actual_positions).items()],
                       'extra': [[*key, n] for key, n in (actual_positions-expected_positions).items()]})
    native = db.Layout()
    native.read(str(native_gds))
    native_tops = list(native.top_cells())
    if len(native_tops) != 1 or native_tops[0].name != design['top']:
        raise ValueError('unexpected native reference top')
    reference_routes = routing_records(native, native_tops[0])
    candidate_routes = routing_records(layout, tops[0])
    changed_routes = sorted(k for k in reference_routes.keys() | candidate_routes.keys()
                            if reference_routes.get(k) != candidate_routes.get(k))
    if changed_routes:
        errors.append({'kind': 'native_routing_hierarchy_changed', 'cells': changed_routes})
    layers = sorted(set((x.layer, x.datatype) for x in layout.layer_infos()+released.layer_infos()))
    checks = []
    for master, count in sorted(expected.items()):
        candidate = layout.cell('Master_'+master)
        reference = released.cell(master)
        if candidate is None or reference is None:
            errors.append({'kind': 'missing_master', 'master': master,
                           'candidate': candidate is not None, 'released': reference is not None})
            continue
        differences = []
        nonempty_layers = 0
        for layer in layers:
            li, ri = layout.find_layer(*layer), released.find_layer(*layer)
            left = db.Region(candidate.begin_shapes_rec(li)) if li is not None else db.Region()
            right = db.Region(reference.begin_shapes_rec(ri)) if ri is not None else db.Region()
            nonempty_layers += int(not right.is_empty())
            xor = left ^ right
            if not xor.is_empty():
                differences.append({'layer': list(layer), 'xor_area_dbu2': xor.area()})
        if differences or not nonempty_layers:
            errors.append({'kind': 'master_geometry_mismatch', 'master': master,
                           'differences': differences, 'empty_released_geometry': not nonempty_layers})
        checks.append({'master': master, 'instances': count, 'nonempty_layers': nonempty_layers,
                       'differences': differences})
    record = {'scope': __doc__.strip(), 'source_sha': inputs['source_sha'],
              'script_sha256': sha(Path(__file__)), 'klayout_version': db.__version__,
              'inputs': {str(f): sha(f) for f in [manifest, db_config, source_def, native_gds, gds, *libraries, *lef_paths]},
              'expected_components': sum(expected.values()), 'gds_master_instances': sum(actual.values()),
              'placement_orientations': dict(orientations),
              'placement_transform_count': sum(actual_positions.values()),
              'native_route_cells_checked': len(reference_routes), 'changed_route_cells': changed_routes,
              'native_routes_sha256': hashlib.sha256(json.dumps(reference_routes, sort_keys=True).encode()).hexdigest(),
              'other_gds_references': dict(other_references), 'master_checks': checks, 'errors': errors,
              'acceptance': 'FAIL_DELIVERY_GEOMETRY' if errors else 'PASS_DELIVERY_GEOMETRY_NOT_SIGNOFF'}
    (out/'result.json').write_text(json.dumps(record, indent=2)+'\n')
    print(record['acceptance'], 'components='+str(sum(expected.values())), 'masters='+str(len(checks)))
    if errors:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
