#!/usr/bin/env python3
"""Check hardened GDS component counts and released master geometry.

Uses ECC's bundled KLayout to compare each instantiated master, layer by layer,
with the frozen GDS libraries. This checks delivery completeness, not top-level
connectivity, instance placement, foundry DRC, device LVS or package acceptance.
"""
import argparse
from collections import Counter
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
    if not libraries:
        raise ValueError('no frozen source GDS libraries')
    for f in libraries:
        if sha(f) != inputs['view_sha256'][str(f)]:
            raise ValueError('released GDS changed: '+str(f))
    source_def = ws/'13_filler_ecc/output'/f'{design["name"]}_filler.def.gz'
    gds = (args.gds_file.resolve() if args.gds_file else
           ws/'22_harden_ecc/output'/f'{design["name"]}_harden.gds')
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
              'inputs': {str(f): sha(f) for f in [manifest, source_def, gds, *libraries]},
              'expected_components': sum(expected.values()), 'gds_master_instances': sum(actual.values()),
              'other_gds_references': dict(other_references), 'master_checks': checks, 'errors': errors,
              'acceptance': 'FAIL_DELIVERY_GEOMETRY' if errors else 'PASS_MASTER_GEOMETRY_AND_COUNTS_ONLY'}
    (out/'result.json').write_text(json.dumps(record, indent=2)+'\n')
    print(record['acceptance'], 'components='+str(sum(expected.values())), 'masters='+str(len(checks)))
    if errors:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
