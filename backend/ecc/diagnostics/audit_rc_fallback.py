#!/usr/bin/env python3
"""Inventory native STA nonbounding RC fallback warnings; never waive timing gates.

Reads parallel corner logs when present, otherwise the serial STA log. Counts
are warning occurrences and unique named arcs, not failing path counts. This
does not measure the error in delay or assert which physical input caused it.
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
        arcs=[dict(source=a, sink=b, occurrences=n) for (a, b), n in sorted(arcs.items())],
        logs=inventory, evidence=evidence,
        status=('UNPARSED_WARNINGS_REQUIRE_REVIEW' if unmatched else
                'NONBOUNDING_FALLBACK_OBSERVED_NOT_SIGNOFF_VALIDATED' if arcs else
                'NO_MATCHING_WARNING_IN_SELECTED_LOGS_NOT_SIGNOFF_PROOF'))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x') as stream:
        json.dump(result, stream, indent=2)
        stream.write('\n')
    print(json.dumps({k: result[k] for k in
                      ['status', 'log_count', 'warning_occurrences', 'unique_arcs']}))


if __name__ == '__main__':
    main()
