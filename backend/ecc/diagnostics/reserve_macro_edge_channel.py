#!/usr/bin/env python3
"""Propose an edge PG corridor while preserving SRAM clock-track alignment.

This is a placement parameter experiment, not connectivity or DRC acceptance.
All downstream ECC stages and original-view checks must run again.
"""
import argparse
from decimal import Decimal as D, ROUND_FLOOR
import hashlib
import json
from pathlib import Path
import re


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    p.add_argument('placements', type=Path)
    p.add_argument('--core-left', type=D, required=True)
    p.add_argument('--core-right', type=D, required=True)
    p.add_argument('--channel', type=D, required=True)
    p.add_argument('--edge', choices=['right', 'left'], default='right')
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    manifest = args.project/'inputs.json'
    inputs = json.loads(manifest.read_text())
    if sha(args.placements) != inputs.get('macro_placements_sha256'):
        raise ValueError('placements differ from the frozen project input')
    lefs = [Path(v) for v in inputs['view_sha256']
            if v.endswith('_ports.lef') and 'derived_views' not in v]
    if len(lefs) != 1:
        raise ValueError('expected one original SRAM LEF')
    lef = lefs[0]
    if sha(lef) != inputs['view_sha256'][str(lef)]:
        raise ValueError('macro view changed')
    width, height = map(D, re.search(r'\bSIZE\s+([\d.]+)\s+BY\s+([\d.]+)', lef.read_text()).groups())
    config = json.loads((args.project/'full/config/db_ecc.json').read_text())
    tech = Path(config['INPUT']['tech_lef_path'])
    if sha(tech) != inputs['view_sha256'][str(tech)]:
        raise ValueError('technology view changed')
    met2 = re.search(r'(?ms)^LAYER MET2\s*$(.*?)^END MET2\s*$', tech.read_text())[1]
    if not re.search(r'DIRECTION\s+VERTICAL\s*;', met2):
        raise ValueError('MET2 must use vertical tracks')
    pitch = D(re.search(r'\bPITCH\s+([\d.]+)', met2)[1])
    placements = json.loads(args.placements.read_text())
    if len(placements) != inputs['macro_count_expected'] or len({v['instance'] for v in placements}) != len(placements):
        raise ValueError('macro inventory mismatch')
    if any(v['orientation'] != 'R0' for v in placements):
        raise ValueError('only R0 SRAMs are supported')
    if not D(0) < args.channel < args.core_right-args.core_left-width:
        raise ValueError('invalid channel width')
    physical_old = [D(str(v['x'])) for v in placements]
    # Reflect only the placement calculation; macro orientation is unchanged.
    # This makes the same ordered gap propagation apply to either core edge.
    def reflect(value):
        return args.core_left+args.core_right-width-value
    old = [reflect(v) if args.edge == 'left' else v for v in physical_old]
    y = [D(str(v['y'])) for v in placements]
    x = old.copy()
    pairs = []
    for i in range(len(x)):
        if not args.core_left <= old[i] <= args.core_right-width:
            raise ValueError('baseline outside core X bounds')
        for j in range(len(x)):
            if i == j or min(y[i]+height, y[j]+height) <= max(y[i], y[j]):
                continue
            if abs(old[i]-old[j]) < width:
                raise ValueError('baseline macros overlap')
            if old[j] < old[i]:
                pairs.append((i, j, min(old[i]-old[j]-width, D('6'))))
        limit = args.core_right-args.channel-width
        if x[i] > limit:
            x[i] += ((limit-x[i])/pitch).to_integral_value(rounding=ROUND_FLOOR)*pitch
    for _ in range(len(x)):
        changed = False
        for i, j, gap in sorted(pairs, key=lambda v: old[v[0]], reverse=True):
            limit = x[i]-width-gap
            if x[j] > limit:
                x[j] += ((limit-x[j])/pitch).to_integral_value(rounding=ROUND_FLOOR)*pitch
                changed = True
        if not changed:
            break
    else:
        raise ValueError('placement propagation did not converge')
    if any(v < args.core_left for v in x):
        raise ValueError('insufficient core width for requested channel')
    x = [reflect(v) if args.edge == 'left' else v for v in x]
    changes = []
    for i, item in enumerate(placements):
        if x[i] != physical_old[i]:
            changes.append({'instance': item['instance'], 'before_x': str(physical_old[i]),
                            'after_x': str(x[i]), 'shift': str(x[i]-physical_old[i])})
        item['x'] = float(x[i])
    record = {'scope': 'candidate placement; full ECC revalidation required',
              'inputs': {str(v): sha(v) for v in [manifest, args.placements, lef, tech]},
              'script_sha256': sha(Path(__file__)), 'macro_size_um': [str(width), str(height)],
              'core_x_um': [str(args.core_left), str(args.core_right)], 'channel_um': str(args.channel),
              'edge': args.edge,
              'track_pitch_um': str(pitch), 'changes': changes,
              'method': 'Integer MET2 pitch shifts away from the chosen edge; preserve min(original gap,6um) between Y-overlapping macros. Y and orientation unchanged.'}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x') as f:
        f.write(json.dumps(placements, separators=(',', ':'))+'\n')
    record['output_sha256'] = sha(args.output)
    args.output.with_suffix('.audit.json').write_text(json.dumps(record, indent=2)+'\n')
    print(f'Proposed {len(changes)} macro shifts; required edge channel {args.channel} um')


if __name__ == '__main__':
    main()
