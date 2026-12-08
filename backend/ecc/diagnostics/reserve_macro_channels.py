#!/usr/bin/env python3
"""Propose SRAM channels with a deterministic, order-preserving placement.

This is a physical parameter experiment, not a minimum foundry spacing rule.
It changes only fixed macro coordinates; rebuild PG, placement, CTS and routing
from floorplan and repeat all checks. It does not edit a routed DEF.
"""
import argparse
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
import re


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dbu(value):
    value = D(str(value)) * 1000
    if value != int(value):
        raise ValueError('coordinate is not an integer nanometer')
    return int(value)


def gaps(points, size, channel):
    result = []
    for i, a in enumerate(points):
        for j, b in enumerate(points[i + 1:], i + 1):
            dx, dy = (abs(a[k] - b[k]) - size[k] for k in (0, 1))
            if max(dx, dy) < channel:
                result.append({'indices': [i, j], 'x_gap_dbu': dx, 'y_gap_dbu': dy})
    return result


def propose(points, size, channel, bounds, steps):
    # Each original nonoverlapping pair keeps one separating axis and its
    # original order. This restricts the search; no global optimality is claimed.
    edges = [[], []]
    for i, a in enumerate(points):
        for j, b in enumerate(points[i + 1:], i + 1):
            delta = [abs(a[k] - b[k]) - size[k] for k in (0, 1)]
            if max(delta) < 0:
                raise ValueError('original macros overlap')
            axis = 0 if delta[0] >= delta[1] else 1
            first, second = (i, j) if a[axis] < b[axis] else (j, i)
            edges[axis].append((first, second))
    answer = [list(p) for p in points]
    for axis in (0, 1):
        step = steps[axis]
        def ceil_grid(value, i):
            origin = points[i][axis]
            return origin + ((value - origin + step - 1) // step) * step
        def floor_grid(value, i):
            origin = points[i][axis]
            return origin + ((value - origin) // step) * step
        incoming = [[] for _ in points]
        outgoing = [[] for _ in points]
        for i, j in edges[axis]:
            outgoing[i].append(j)
            incoming[j].append(i)
        order = sorted(range(len(points)), key=lambda i: (points[i][axis], i))
        upper = [floor_grid(bounds[axis + 2] - size[axis], i) for i in range(len(points))]
        distance = size[axis] + channel
        for i in reversed(order):
            for j in outgoing[i]:
                upper[i] = min(upper[i], floor_grid(upper[j] - distance, i))
        for i in order:
            lower = ceil_grid(bounds[axis], i)
            for j in incoming[i]:
                lower = max(lower, ceil_grid(answer[j][axis] + distance, i))
            if lower > upper[i]:
                raise ValueError('channel infeasible under retained ordering and bounds')
            answer[i][axis] = min(max(points[i][axis], lower), upper[i])
    if gaps(answer, size, channel):
        raise ValueError('independent all-pairs channel check failed')
    for old, new in zip(points, answer):
        for axis in (0, 1):
            if not bounds[axis] <= new[axis] <= bounds[axis + 2] - size[axis]:
                raise ValueError('macro outside permitted bounds')
            if (new[axis] - old[axis]) % steps[axis]:
                raise ValueError('alignment residue changed')
    return answer, edges


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    p.add_argument('--channel', type=D, required=True, help='minimum channel in micrometers')
    p.add_argument('--bounds', type=D, nargs=4, required=True, metavar=('X0', 'Y0', 'X1', 'Y1'))
    p.add_argument('--y-step', type=D, default=D('1.8'), help='preserve original Y residue on this pitch')
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    manifest = a.project / 'inputs.json'
    inputs = json.loads(manifest.read_text())
    placements = Path(inputs['parameters']['macro_placements'])
    if sha(placements) != inputs['macro_placements_sha256']:
        raise ValueError('macro placements changed')
    lef, = [Path(f) for f in inputs['view_sha256'] if f.endswith('_ports.lef') and 'derived_views' not in f]
    tech, = [Path(f) for f in inputs['view_sha256'] if f.endswith('/N551P6M_ecos.lef')]
    for f in (lef, tech):
        if sha(f) != inputs['view_sha256'][str(f)]:
            raise ValueError('frozen view changed: ' + str(f))
    size = tuple(dbu(x) for x in re.search(r'\bSIZE\s+([\d.]+)\s+BY\s+([\d.]+)', lef.read_text()).groups())
    met2 = re.search(r'(?ms)^LAYER MET2\s*$(.*?)^END MET2\s*$', tech.read_text())[1]
    pitch = dbu(re.search(r'\bPITCH\s+([\d.]+)', met2)[1])
    items = json.loads(placements.read_text())
    if len(items) != inputs['macro_count_expected'] or len({x['instance'] for x in items}) != len(items):
        raise ValueError('unexpected macro inventory')
    if any(x['orientation'] != 'R0' for x in items):
        raise ValueError('this proposal supports R0 only')
    points = [(dbu(x['x']), dbu(x['y'])) for x in items]
    channel, bounds, steps = dbu(a.channel), list(map(dbu, a.bounds)), (pitch, dbu(a.y_step))
    if channel <= 0 or min(steps) <= 0:
        raise ValueError('channel and alignment steps must be positive')
    result, edges = propose(points, size, channel, bounds, steps)
    changes = []
    for i, item in enumerate(items):
        if list(points[i]) != result[i]:
            changes.append({'instance': item['instance'], 'before_dbu': points[i], 'after_dbu': result[i]})
        item.update(x=result[i][0] / 1000, y=result[i][1] / 1000)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with a.output.open('x') as stream:
        stream.write(json.dumps(items, indent=2) + '\n')
    audit = {
        'scope': __doc__.strip(), 'status': 'PROPOSAL_REQUIRES_COMPLETE_IMPLEMENTATION',
        'script_sha256': sha(Path(__file__)),
        'inputs': {str(f): sha(f) for f in (manifest, placements, lef, tech)},
        'macro_size_dbu': size, 'bounds_dbu': bounds, 'channel_dbu': channel,
        'alignment_steps_dbu': steps, 'changes': changes,
        'old_channel_conflicts': gaps(points, size, channel),
        'new_channel_conflicts': gaps(result, size, channel),
        'order_constraints': edges, 'output_sha256': sha(a.output),
        'no_global_optimality_claim': True,
    }
    with a.output.with_suffix('.audit.json').open('x') as stream:
        stream.write(json.dumps(audit, indent=2) + '\n')
    print(f'{len(changes)} macros moved; {len(audit["old_channel_conflicts"])} conflicts -> 0')


if __name__ == '__main__':
    main()
