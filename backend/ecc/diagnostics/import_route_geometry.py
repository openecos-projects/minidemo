#!/usr/bin/env python3
"""Import verified route geometry into a separately filled version of that design.

This is an external physical ECO, not a native routing/filler success record.
Keep all filled instance attributes, signal endpoints, PAD pins and supply
endpoints. Require exact original PG geometry, via definitions and all original
instance attributes before importing. Only explicitly permitted extra filler
masters may occur. The result requires fresh DRC, independent-reference LVS,
original-golden LEC, extraction, timing and manufacturing checks.
"""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import re

from def_specialnets import specialnet_signature
from probe_routing_layers import physical_signature, read_def

ROOT = Path(__file__).resolve().parents[3]


def absolute(path):
    return (path if path.is_absolute() else ROOT / path).resolve()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def section(text, name):
    match = re.search(r'(?ms)^' + name + r'\s+\d+\s*;\n(.*?)^END ' + name + r'\s*$', text)
    if not match:
        raise ValueError('required section missing: ' + name)
    return match


def transfer(original, improved, filled, allowed):
    a, b, f = map(physical_signature, (original, improved, filled))
    for key in ['components', 'endpoints', 'pins']:
        if a[key] != b[key]:
            raise ValueError('route ECO changes original ' + key)
    if any(f['components'].get(k) != v for k, v in a['components'].items()):
        raise ValueError('filled layout changes an original instance attribute')
    added = {k: v for k, v in f['components'].items() if k not in a['components']}
    if any(v[0] not in allowed for v in added.values()):
        raise ValueError('unexpected added cell master')
    if any(f[key] != a[key] for key in ['endpoints', 'pins']):
        raise ValueError('filled layout changes signal endpoints or PAD pins')
    for field in ['UNITS DISTANCE MICRONS', 'DIEAREA']:
        values = [re.search(re.escape(field) + r'\s+(.*?);', s)[1].split()
                  for s in (original, improved, filled)]
        if values[0] != values[1] or values[0] != values[2]:
            raise ValueError('changed ' + field)
    vias = [' '.join(section(s, 'VIAS')[1].split()) for s in (original, improved, filled)]
    if vias[0] != vias[1] or vias[0] != vias[2]:
        raise ValueError('via definitions differ')
    sa, sb, sf = map(specialnet_signature, (original, improved, filled))
    if not sa.keys() == sb.keys() == sf.keys():
        raise ValueError('supply net inventory changed')
    for name in sa:
        if sa[name]['endpoints'] != sb[name]['endpoints']:
            raise ValueError('route ECO changes original supply endpoints')
        original_endpoints = Counter(sa[name]['endpoints'])
        filled_endpoints = Counter(sf[name]['endpoints'])
        if original_endpoints - filled_endpoints:
            raise ValueError('filled layout loses original supply endpoints')
        if any(instance not in added for instance, _ in filled_endpoints - original_endpoints):
            raise ValueError('filled layout adds a non-filler supply endpoint')
        if sa[name]['geometry_and_attributes'] != sf[name]['geometry_and_attributes']:
            raise ValueError('filled layout PG differs from original route geometry')
    # Import whole signal route bodies to avoid relying on native reroute
    # determinism. Endpoint equality above is mandatory; all other sections stay.
    signal = section(filled, 'NETS')
    candidate = filled[:signal.start(1)] + section(improved, 'NETS')[1] + filled[signal.end(1):]
    improved_special = {name: body.partition('+')[2] for name, body in re.findall(
        r'(?ms)^\s*-\s+(\S+)(.*?);', section(improved, 'SPECIALNETS')[1])}
    supply = section(candidate, 'SPECIALNETS')
    names = set()

    def update(match):
        name, body = match[1], match[2]
        if name in names:
            raise ValueError('duplicate supply net')
        names.add(name)
        head, separator, _ = body.partition('+')
        if not separator:
            raise ValueError('missing supply attributes')
        return '- ' + name + head + '+' + improved_special[name] + ';'

    body = re.sub(r'^-\s+(\S+)(.*?);', update, supply[1], flags=re.M | re.S)
    if names != set(sa):
        raise ValueError('incomplete supply geometry transfer')
    candidate = candidate[:supply.start(1)] + body + candidate[supply.end(1):]
    c = physical_signature(candidate)
    if any(c[key] != f[key] for key in ['components', 'endpoints', 'pins']):
        raise ValueError('import changes filled design invariants')
    sc = specialnet_signature(candidate)
    if any(sc[name]['endpoints'] != sf[name]['endpoints'] or
           sc[name]['geometry_and_attributes'] != sb[name]['geometry_and_attributes'] for name in sc):
        raise ValueError('import does not preserve supply endpoints and exact proposed geometry')
    if section(candidate, 'NETS')[1] != section(improved, 'NETS')[1]:
        raise ValueError('imported signal routes differ')
    return candidate, {'original_instances': len(a['components']),
                       'filled_instances': len(f['components']),
                       'additional_filler_instances': len(added),
                       'additional_filler_masters': sorted({v[0] for v in added.values()}),
                       'all_filled_instances_endpoints_pins_preserved': True,
                       'all_filled_supply_endpoints_preserved': True,
                       'signal_routes_exactly_match_proposal': True,
                       'pg_geometry_exactly_matches_proposal': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--original-route', required=True, type=Path)
    parser.add_argument('--improved-route', required=True, type=Path)
    parser.add_argument('--filled', required=True, type=Path)
    parser.add_argument('--allowed-added-master', required=True, action='append')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    original, improved, filled, out = map(absolute, (
        args.original_route, args.improved_route, args.filled, args.output))
    paths = [Path(__file__), Path(__file__).with_name('def_specialnets.py'),
             Path(__file__).with_name('probe_routing_layers.py'), original, improved, filled]
    inputs = {str(p): sha(p) for p in paths}
    candidate, review = transfer(*(read_def(p) for p in [original, improved, filled]),
                                 set(args.allowed_added_master))
    if any(sha(Path(p)) != h for p, h in inputs.items()):
        raise ValueError('input changed during import')
    out.mkdir(parents=True, exist_ok=False)
    path = out / 'candidate.def.gz'
    path.write_bytes(gzip.compress(candidate.encode(), mtime=0))
    record = {'scope': __doc__.strip(), 'status': 'GEOMETRY_IMPORTED_REQUIRES_ALL_DOWNSTREAM_CHECKS',
              'inputs': inputs, 'allowed_added_masters': args.allowed_added_master,
              'candidate_sha256': sha(path), 'invariants': review}
    (out / 'record.json').write_text(json.dumps(record, indent=2) + '\n')
    print(json.dumps(review))


if __name__ == '__main__':
    main()
