#!/usr/bin/env python3
"""Inventory native STA nonbounding RC fallback warnings; never waive timing gates.

Reads parallel corner logs when present, otherwise the serial STA log, and
inventories RC failure flags in available native timing-path JSON files. Warning
and reported-path counts are separate; neither proves exhaustive path coverage.
This does not measure delay error or assert which physical input caused it.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from summarize_results import ref


def parse(text):
    matches, unparsed = [], []
    pattern = re.compile(
        r'RC receiver crossing failed: (\S+) -> (\S+) (max|min) (rise|fall); '
        r'nonbounding RC fallback: zero delay and source slew; timing path retained$')
    for number, raw in enumerate(text.splitlines(), 1):
        if 'nonbounding RC fallback' not in raw:
            continue
        line = re.sub(r'\x1b\[[0-9;]*m', '', raw)
        match = pattern.search(line)
        if match:
            source, sink, analysis, edge = match.groups()
            matches.append(dict(line=number, source=source, sink=sink,
                                analysis=analysis, edge=edge))
        else:
            unparsed.append(dict(line=number, text=line))
    return matches, unparsed


def flagged_paths(data):
    if not isinstance(data.get('paths'), list):
        raise ValueError('timing JSON has no path list')
    result = []
    for path in data['paths']:
        points = [path]
        for field in ['stages', 'launch_clock_path', 'capture_clock_path']:
            values = path.get(field, [])
            if not isinstance(values, list):
                raise ValueError('invalid timing path field: ' + field)
            points.extend(values)
        flags = []
        for point in points:
            if not isinstance(point, dict):
                raise ValueError('non-object timing point')
            for field in ['rc_nonbounding', 'rc_failed']:
                if field in point and not isinstance(point[field], bool):
                    raise ValueError('non-boolean RC failure flag')
                if point.get(field) is True:
                    flags.append(dict(field=field, pin=point.get('pin')))
        if flags:
            result.append({**{k: path.get(k) for k in
                              ['path_id', 'analysis_type', 'start_point', 'end_point']},
                           'flags': flags})
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workspace', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    ws = args.workspace.resolve()
    stage, = ws.glob('*_sta_ecc')
    logs = sorted((stage / 'log').glob('sta-corner-*.log'))
    mode = 'parallel_corner_logs' if logs else 'serial_log'
    if not logs:
        logs = [stage / 'log/sta.log']
    inventory, arcs, unmatched = [], Counter(), 0
    for path in logs:
        raw = path.read_bytes()
        matches, unparsed = parse(raw.decode(errors='replace'))
        arcs.update((m['source'], m['sink']) for m in matches)
        unmatched += len(unparsed)
        inventory.append(dict(log=ref(path, raw), occurrences=len(matches),
                              warnings=matches, unparsed=unparsed))
    timing = []
    for path in sorted((stage / 'feature').glob('*/*/timing_paths.json')):
        raw = path.read_bytes()
        data = json.loads(raw)
        flagged = flagged_paths(data)
        timing.append(dict(file=ref(path, raw), reported_paths=len(data['paths']),
                           flagged_paths=flagged, flagged_path_count=len(flagged)))
    flagged_count = sum(x['flagged_path_count'] for x in timing)
    flow = ws / 'home/flow.json'
    states = {s['name']: s['state'] for s in json.loads(flow.read_text())['steps']}
    evidence = [ref(flow)]
    for relative in ['feature/sta.step.json', 'analysis/qor_summary.json']:
        path = stage / relative
        if path.exists():
            evidence.append(ref(path))
    result = dict(
        scope=__doc__, recorder=ref(Path(__file__)), mode=mode,
        sta_execution_state=states.get('sta'), log_count=len(logs),
        warning_occurrences=sum(x['occurrences'] for x in inventory),
        unique_arcs=len(arcs), unparsed_warning_count=unmatched,
        timing_feature_files=timing, timing_feature_count=len(timing),
        flagged_reported_path_count=flagged_count,
        arcs=[dict(source=a, sink=b, occurrences=n) for (a, b), n in sorted(arcs.items())],
        logs=inventory, evidence=evidence,
        status=('UNPARSED_WARNINGS_REQUIRE_REVIEW' if unmatched else
                'NONBOUNDING_FALLBACK_OBSERVED_NOT_SIGNOFF_VALIDATED' if arcs or flagged_count else
                'NO_MATCHING_WARNING_IN_SELECTED_LOGS_NOT_SIGNOFF_PROOF'))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps({k: result[k] for k in
                      ['status', 'log_count', 'warning_occurrences', 'unique_arcs',
                       'timing_feature_count', 'flagged_reported_path_count']}))


if __name__ == '__main__':
    main()
