#!/usr/bin/env python3
"""Compare dual-engine original-macro DRC of one isolated routing candidate.

This classifies recorded violations only. A mention of VDD/VSS identifies an
involved net; it is not geometric proof of root cause or final chip acceptance.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('component', type=Path)
    p.add_argument('--output', required=True, type=Path)
    a = p.parse_args()
    candidate = a.component / 'candidate.def.gz'
    files = [candidate]
    maps, engines = [], []
    for version in ['20261207', '20261208']:
        directory = a.component / ('original-drc-' + version)
        result, violations = directory / 'result.json', directory / 'drc/violation_map.json'
        r = json.loads(result.read_text())
        v = json.loads(violations.read_text())
        assert r['macro_view_role'] == 'original'
        assert r['input_def_sha256'] == sha(candidate)
        assert r['violations_sha256'] == sha(violations)
        assert r['violation_count'] == len(v)
        assert r['distribution'] == dict(Counter(x['type'] for x in v))
        maps.append(v)
        engines.append(r['native_binary_sha256'])
        files += [result, violations]
    assert engines[0] != engines[1], 'dual-version check requires distinct engines'
    exact = Counter(json.dumps(v, sort_keys=True) for v in maps[0]) == Counter(
        json.dumps(v, sort_keys=True) for v in maps[1])
    counts, nets = Counter(), Counter()
    for v in maps[0]:
        kind = 'involves_supply' if {'VDD', 'VSS'}.intersection(v['net']) else 'other'
        counts[(v['type'], v['original_layer'], kind)] += 1
        nets.update(v['net'])
    record = {
        'scope': __doc__.strip(), 'script_sha256': sha(Path(__file__)),
        'inputs': {str(f): sha(f) for f in files}, 'native_engines': engines,
        'exact_violation_multiset_parity': exact, 'violation_count': len(maps[0]),
        'supply_involved_count': sum(n for k, n in counts.items() if k[2] == 'involves_supply'),
        'distribution': [{'type': k[0], 'layer': k[1], 'category': k[2], 'count': n}
                         for k, n in sorted(counts.items())],
        'most_frequent_nets': nets.most_common(20),
        'status': 'DUAL_ENGINE_PARITY_NO_CHIP_ACCEPTANCE' if exact else 'ENGINE_DISAGREEMENT',
    }
    with a.output.open('x') as f:
        f.write(json.dumps(record, indent=2) + '\n')
    print(record['status'], record['violation_count'], record['supply_involved_count'])


if __name__ == '__main__':
    main()
