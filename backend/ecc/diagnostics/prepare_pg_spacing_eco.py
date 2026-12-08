#!/usr/bin/env python3
"""Propose one-site right shifts for narrowly diagnosed PG-boundary spacing.

Explicit external placement ECO, not an ECC automatic-repair result. Requires
native original-view DRC, LEC and all implementation gates after application.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_padframe import lef_cells
from prepare_drv_size_eco import components, nets, normalized


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workspace', type=Path, required=True)
    p.add_argument('--def-file', type=Path, required=True)
    p.add_argument('--drc-directory', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    ws, source, drc, out = [v.resolve() for v in
                            [args.workspace, args.def_file, args.drc_directory, args.output]]
    db_file, inputs_file = ws / 'config/db_ecc.json', ws.parent / 'inputs.json'
    inputs = json.loads(inputs_file.read_text())
    lefs = [Path(f) for f in json.loads(db_file.read_text())['INPUT']['lef_paths']]
    cells = {}
    for lef in lefs:
        assert sha(lef) in inputs['view_sha256'].values()
        cells.update(lef_cells(lef))
    result = json.loads((drc / 'result.json').read_text())
    assert result['macro_view_role'] == 'original'
    assert result['input_def_sha256'] == sha(source)
    assert set(result['distribution']) == {'parallel_run_length_spacing'}
    text = source.read_text()
    assert re.search(r'UNITS DISTANCE MICRONS\s+1000\s*;', text)
    cs = components(text)
    rows = {}
    placement = r'\+ (PLACED|FIXED)\s*\(\s*(\d+)\s+(\d+)\s*\)\s+(\S+)'
    for name, (master, body) in cs.items():
        m = re.search(placement, body)
        assert m, 'unplaced/unsupported component: ' + name
        x, y = map(int, m.group(2, 3))
        w, h = [round(float(v) * 1000) for v in cells[master]['size']]
        if m[4] in ['E', 'W', 'FE', 'FW']:
            w, h = h, w
        rows[name] = dict(x=x, y=y, w=w, h=h, kind=m[1], orient=m[4], master=master)
    spacing = drc / 'drc/parallel_run_length_spacing.txt'
    targets = set()
    for line in spacing.read_text().splitlines():
        fields = line.split()
        a, b, c, d = map(int, fields[:4])
        assert fields[4] == 'MET2' and int(fields[-1]) == 100 and c-a == 90
        matches = [name for name, r in rows.items() if
                   r['x'] < c+100 and r['x']+r['w'] > a-100 and
                   r['y'] < d+100 and r['y']+r['h'] > b-100]
        assert len(matches) == 1
        name = matches[0]
        assert rows[name]['x'] == a and rows[name]['master'].startswith('GXNOR2X1_')
        targets.add(name)
    assert len(targets) == result['violation_count']
    shifts = {}

    def reserve(name, recursion=0):
        assert recursion < 10, 'too many adjacent cells to move'
        if name in shifts:
            return
        r = rows[name]
        assert r['kind'] == 'PLACED' and r['h'] == 1800 and r['orient'] in ['N', 'FS']
        assert r['x'] % 200 == 0
        shifts[name] = 200
        nx = r['x'] + 200
        for other, s in rows.items():
            if other == name:
                continue
            ox = s['x'] + shifts.get(other, 0)
            if nx < ox+s['w'] and nx+r['w'] > ox and r['y'] < s['y']+s['h'] and r['y']+r['h'] > s['y']:
                assert s['x'] >= r['x']+r['w'], 'preexisting or non-right collision'
                reserve(other, recursion+1)
    for name in sorted(targets):
        reserve(name)
    assert len(shifts) <= len(targets) + 10
    die = re.search(r'DIEAREA\s*\(\s*(\d+)\s+(\d+)\s*\)\s*\(\s*(\d+)\s+(\d+)\s*\)', text)
    assert die
    for name, dx in shifts.items():
        r = rows[name]
        assert r['x']+dx+r['w'] <= int(die[3])
        for other, s in rows.items():
            if other == name:
                continue
            x, ox = r['x']+dx, s['x']+shifts.get(other, 0)
            assert not (x < ox+s['w'] and x+r['w'] > ox and r['y'] < s['y']+s['h'] and r['y']+r['h'] > s['y']), other
    section = re.search(r'(?ms)^\s*COMPONENTS\s+\d+\s*;.*?^\s*END COMPONENTS', text)
    replaced = set()
    def entry(m):
        name = normalized(m[2])
        if name not in shifts:
            return m[0]
        assert name not in replaced
        replaced.add(name)
        def position(pos):
            assert pos[1] == 'PLACED'
            return '+ PLACED ( '+str(int(pos[2])+shifts[name])+' '+pos[3]+' ) '+pos[4]
        value, count = re.subn(placement, position, m[0])
        assert count == 1
        return value
    body = re.sub(r'(?ms)^(\s*-\s+)(\S+)\s+\S+.*?;', entry, section[0])
    candidate = text[:section.start()]+body+text[section.end():]
    assert replaced == set(shifts)
    assert {k:v[0] for k,v in components(candidate).items()} == {k:v[0] for k,v in cs.items()}
    assert nets(candidate) == nets(text)
    out.mkdir(parents=True, exist_ok=False)
    path = out / 'candidate.def'
    path.write_text(candidate)
    record = {'scope': 'External one-site placement ECO; no flow or signoff acceptance',
              'inputs': {str(f):sha(f) for f in [Path(__file__), source, db_file, inputs_file, spacing, drc/'result.json', *lefs]},
              'targets': sorted(targets), 'moves': [{'instance':name, 'dx_dbu':dx, 'before':rows[name]} for name,dx in shifts.items()],
              'unchanged_masters_nets_fixed_instances_and_noncomponent_sections': True,
              'no_affected_cell_overlap': True, 'candidate': {'path':str(path), 'sha256':sha(path)}}
    (out / 'record.json').write_text(json.dumps(record, indent=2)+'\n')
    print('Proposed', len(shifts), 'one-site shifts; full native validation required')


if __name__ == '__main__':
    main()
