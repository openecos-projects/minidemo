#!/usr/bin/env python3
"""Locate reported MET2 spacing boxes between vertical PG stripes and vias.

This is arithmetic diagnosis, not a DRC engine. Only explicit default LEF via
rectangles and two-point vertical DEF STRIPE segments are recognized. Unmatched
reports stay unmatched; no rule, geometry or acceptance limit is changed.
"""
import argparse
from collections import Counter
from decimal import Decimal
import gzip
import hashlib
import json
from pathlib import Path
import re

from prepare_drv_size_eco import nets


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def vertical_pg_stripes(layout, supplies):
    section = re.search(r'(?ms)^SPECIALNETS\s+\d+\s*;(.*?)^END SPECIALNETS', layout)
    if not section:
        raise ValueError('SPECIALNETS missing')
    result = {}
    for name, body in re.findall(r'(?ms)^\s*-\s+(\S+)(.*?);', section[1]):
        if name not in supplies:
            continue
        rectangles = []
        for line in body.splitlines():
            if not re.search(r'\bMET2\s+[1-9]\d*\s+\+ SHAPE STRIPE', line):
                continue
            match = re.fullmatch(
                r'\s*(?:NEW|\+ ROUTED) MET2 (\d+) \+ SHAPE STRIPE '
                r'\( (-?\d+) (-?\d+) \) \( (\*|-?\d+) (-?\d+) \)\s*', line)
            if not match:
                raise ValueError('Unsupported MET2 STRIPE syntax: ' + line)
            width, x, y1, x2, y2 = match.groups()
            width, x, y1, y2 = map(int, [width, x, y1, y2])
            if (x2 != '*' and int(x2) != x) or width % 2 or y2 <= y1:
                raise ValueError('Expected ascending vertical, even-width MET2 stripe')
            rectangles.append([x-width//2, y1, x+width//2, y2])
        result[name] = rectangles
    if set(result) != set(supplies) or not all(result.values()):
        raise ValueError('Required supply stripes missing')
    return result


def default_via_rectangles(tech, units):
    result = {}
    def to_dbu(value):
        number = Decimal(value)*units
        if number != int(number):
            raise ValueError('Via rectangle is not exactly representable in DEF DBU')
        return int(number)
    for name, body in re.findall(r'(?ms)^VIA\s+(\S+)\s+DEFAULT\s*\n(.*?)^END\s+\1\s*$', tech):
        metal = re.search(r'(?s)\bLAYER\s+MET2\s*;(.*?)(?=\bLAYER\b|$)', body)
        if metal:
            result[name] = [list(map(to_dbu, row)) for row in re.findall(
                r'RECT\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s*;', metal[1])]
    if not result:
        raise ValueError('No explicit default MET2 via rectangles')
    return result


def gap_matches(box, signal_route, stripes, vias):
    if (len(box) != 4 or any(not isinstance(value, int) for value in box)
            or box[0] >= box[2] or box[1] >= box[3]):
        raise ValueError('Reported gap must be a positive-area integer DBU box')
    result = []
    for _, x, y, name in re.findall(
            r'\b(MET\d|T4M2)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\w+)', signal_route):
        for local in vias.get(name, []):
            x, y = int(x), int(y)
            via = [local[0]+x, local[1]+y, local[2]+x, local[3]+y]
            for stripe in stripes:
                lo, hi = max(stripe[1], via[1]), min(stripe[3], via[3])
                gap = None
                if stripe[2] <= via[0]:
                    gap = [stripe[2], lo, via[0], hi]
                elif via[2] <= stripe[0]:
                    gap = [via[2], lo, stripe[0], hi]
                if hi > lo and gap == box:
                    result.append({'via': name, 'center_dbu': [x, y],
                                   'signal_m2_rect_dbu': via,
                                   'pg_stripe_rect_dbu': stripe,
                                   'gap_dbu': box[2]-box[0]})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--def-file', type=Path, required=True)
    parser.add_argument('--tech-lef', type=Path, required=True)
    parser.add_argument('--violations', type=Path, required=True)
    parser.add_argument('--supply', action='append', help='Default VDD and VSS')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    layout = (gzip.open(args.def_file, 'rt').read() if args.def_file.suffix == '.gz'
              else args.def_file.read_text())
    unit = re.search(r'UNITS DISTANCE MICRONS\s+(\d+)\s*;', layout)
    if not unit:
        raise ValueError('DEF units missing')
    units = int(unit[1])
    supplies = args.supply or ['VDD', 'VSS']
    pg = vertical_pg_stripes(layout, supplies)
    vias = default_via_rectangles(args.tech_lef.read_text(), units)
    signal_nets = nets(layout)
    violations = json.loads(args.violations.read_text())
    rows = []
    for item in violations:
        supplies_hit = set(item['net']) & set(pg)
        if (item['type'] != 'parallel_run_length_spacing'
                or item['original_layer'] != 'MET2' or len(supplies_hit) != 1):
            continue
        supply, = supplies_hit
        signals = [name for name in item['net'] if name not in pg]
        if len(signals) != 1 or signals[0] not in signal_nets:
            raise ValueError('Expected exactly one known signal net')
        box = item['shape'][:4]
        matches = gap_matches(box, signal_nets[signals[0]][1], pg[supply], vias)
        rows.append({'violation': item, 'geometry_matches': matches})
    report = {
        'scope': __doc__,
        'inputs': {str(path.resolve()): sha(path) for path in
                   [Path(__file__), Path(__file__).with_name('prepare_drv_size_eco.py'),
                    args.def_file, args.tech_lef, args.violations]},
        'dbu_per_um': units, 'reported_total': len(violations),
        'pg_met2_spacing_count': len(rows),
        'exact_stripe_vs_via_gap_match_count': sum(bool(row['geometry_matches']) for row in rows),
        'matched_gaps_dbu': dict(Counter(str(row['geometry_matches'][0]['gap_dbu'])
                                        for row in rows if row['geometry_matches'])),
        'rows': rows, 'pg_stripe_count': {name: len(rects) for name, rects in pg.items()},
    }
    (args.output/'record.json').write_text(json.dumps(report, indent=2)+'\n')
    (args.output/'m2_pg_stripes.json').write_text(json.dumps(pg, indent=2)+'\n')
    print({key: value for key, value in report.items() if key not in ['scope', 'inputs', 'rows']})


if __name__ == '__main__':
    main()
