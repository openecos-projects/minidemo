#!/usr/bin/env python3
"""Replace abstract-plus-GDS masters with released geometry in an isolated GDS.

This is an external delivery repair experiment, not native ECC signoff. The
original GDS is preserved. Top-level references and every non-master cell's
direct shapes/references must remain unchanged. Independent geometry and
foundry checks are still required on the resulting file.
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


def cell_signature(cell, layout):
    """Canonical direct records, independent of internal cell index renumbering."""
    values = []
    for layer in layout.layer_indices():
        info = layout.get_info(layer)
        for shape in cell.shapes(layer).each():
            values.append(('shape', info.layer, info.datatype, shape.to_s()))
    for inst in cell.each_inst():
        values.append(('instance', layout.cell(inst.cell_index).name, str(inst.cplx_trans),
                       str(inst.a), str(inst.b), inst.na, inst.nb))
    return hashlib.sha256(repr(sorted(values)).encode()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    p.add_argument('--workspace', required=True)
    p.add_argument('--tool-internal', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    project = args.project.resolve()
    workspace = project/args.workspace
    manifest = project/'inputs.json'
    inputs = json.loads(manifest.read_text())
    design = tomllib.loads((project/'ecc.toml').read_text())['design']
    gds = workspace/'22_harden_ecc/output'/f'{design["name"]}_harden.gds'
    source_def = workspace/'13_filler_ecc/output'/f'{design["name"]}_filler.def.gz'
    libraries = [Path(v) for v in inputs['view_sha256'] if v.endswith('.gds')]
    if not libraries:
        raise ValueError('no frozen GDS libraries')
    for f in libraries:
        if sha(f) != inputs['view_sha256'][str(f)]:
            raise ValueError('source GDS changed: '+str(f))
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(args.tool_internal.resolve()))
    import klayout.db as db

    source_sha = sha(gds)
    layout, released = db.Layout(), db.Layout()
    layout.read(str(gds))
    for f in libraries:
        released.read(str(f))
    if not math.isclose(layout.dbu, released.dbu, rel_tol=1e-12):
        raise ValueError('different GDS units')
    tops = list(layout.top_cells())
    if len(tops) != 1 or tops[0].name != design['top']:
        raise ValueError('unexpected top cells')
    expected = Counter(re.findall(r'^\s*-\s+\S+\s+(\S+)',
                       re.search(r'\bCOMPONENTS\s+\d+\s*;(.*?)\bEND COMPONENTS',
                                 gzip.open(source_def, 'rt').read(), re.S)[1], re.M))
    actual = Counter()
    for inst in tops[0].each_inst():
        name = layout.cell(inst.cell_index).name
        if name.startswith('Master_'):
            actual[name[7:]] += inst.size()
    if actual != expected:
        raise ValueError('component counts differ; geometry-only restoration is insufficient')
    before = {c.name: cell_signature(c, layout) for c in layout.each_cell()
              if not c.name.startswith('Master_')}
    layers = sorted(set((x.layer, x.datatype) for x in layout.layer_infos()+released.layer_infos()))
    changes = []
    for name in sorted(expected):
        cell, reference = layout.cell('Master_'+name), released.cell(name)
        if cell is None or reference is None or reference.bbox().empty():
            raise ValueError('missing released master: '+name)
        differences = []
        for layer in layers:
            left_i, right_i = layout.find_layer(*layer), released.find_layer(*layer)
            left = db.Region(cell.begin_shapes_rec(left_i)) if left_i is not None else db.Region()
            right = db.Region(reference.begin_shapes_rec(right_i)) if right_i is not None else db.Region()
            if not (left ^ right).is_empty():
                differences.append({'layer': list(layer), 'extra_area_dbu2': (left-right).area(),
                                    'missing_area_dbu2': (right-left).area()})
        if differences:
            cell.clear()
            cell.copy_tree(reference)
            changes.append({'master': name, 'instances': expected[name], 'differences_before': differences})
    changed_unrelated = [name for name, signature in before.items()
                         if layout.cell(name) is None or cell_signature(layout.cell(name), layout) != signature]
    if changed_unrelated:
        raise ValueError('non-master cells changed: '+str(changed_unrelated))
    candidate = out/'restored.gds'
    # Replaced masters can leave old library helpers unreferenced. Export the
    # design hierarchy, without turning those helpers into extra GDS tops.
    options = db.SaveLayoutOptions()
    options.select_cell(tops[0].cell_index())
    layout.write(str(candidate), options)
    if sha(gds) != source_sha:
        raise ValueError('original GDS changed during audit')
    record = {'scope': __doc__.strip(), 'script_sha256': sha(Path(__file__)),
              'source_sha': inputs['source_sha'], 'klayout_version': db.__version__,
              'inputs': {str(f): sha(f) for f in [manifest, source_def, gds, *libraries]},
              'changes': changes, 'non_master_direct_cells_checked': len(before),
              'export_scope': 'design top and all reachable descendants; unreferenced old helper definitions omitted',
              'non_master_signatures_sha256': hashlib.sha256(json.dumps(before, sort_keys=True).encode()).hexdigest(),
              'candidate': {'path': str(candidate), 'sha256': sha(candidate)},
              'acceptance': 'CANDIDATE_REQUIRES_INDEPENDENT_GEOMETRY_AND_SIGNOFF_CHECKS'}
    (out/'record.json').write_text(json.dumps(record, indent=2)+'\n')
    print('Released masters restored:', len(changes))


if __name__ == '__main__':
    main()
