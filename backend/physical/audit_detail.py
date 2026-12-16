#!/usr/bin/env python3
"""Audit detailed routing, compositional equivalence, and estimated STA evidence."""
import argparse
import json
import re
from pathlib import Path
from audit import ROOT, sha


def check_hashes(mapping):
    for name, digest in mapping.items():
        path = Path(name)
        assert sha(path if path.is_absolute() else ROOT / path) == digest, name


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--tag', required=True)
    args = parser.parse_args()
    assert re.fullmatch(r'[A-Za-z0-9_-]+', args.tag)
    out = ROOT / 'build/physical' / args.tag
    inputs = json.loads((out / 'inputs.json').read_text())
    route = json.loads((out / 'results.json').read_text())
    assert route['inputs_sha256'] == sha(out / 'inputs.json')
    assert route['log_sha256'] == sha(out / 'flow.log')
    assert inputs['config_sha256'] == sha(out / 'config.tcl')
    for mapping in [inputs['inputs'], inputs['parent_inputs']['inputs'],
                    inputs['parent_inputs']['soc_sources']]:
        check_hashes(mapping)
    for name, digest in route['artifacts'].items():
        assert sha(out / name) == digest, name
    eqdir = out / 'equivalence'
    proof = json.loads((eqdir / 'results.json').read_text())
    check_hashes(proof['inputs'])
    assert proof['inputs'][str(out / 'routed.v')] == sha(out / 'routed.v')
    assert proof['status'] == 'PASS_COMPOSITIONAL_EQUIVALENCE'
    assert set(proof['negative_controls_detected']) == {
        'ff_data', 'ff_clock', 'sram_config', 'rom_address', 'tie_polarity', 'top_output'}
    timing = json.loads((out / 'post_route/results.json').read_text())
    assert timing['unrouted_negative_rejected'] is True
    assert timing['missing_required_nets'] == 0
    check_hashes(timing['inputs'])
    for name, digest in timing['artifacts'].items():
        assert sha(out / 'post_route' / name) == digest, name
    passed = route['status'] == 'DRC_CLEAN' and timing['status'] == 'PASS_ESTIMATED_POST_ROUTE'
    result = dict(status='PASS_DETAIL_ESTIMATED_TIMING' if passed else 'NOT_CLOSED',
                  routed=timing['routed'], router_drc_count=route['drc_count'],
                  drc_count=timing['drc_count'], drc_types=timing['drc_types'],
                  nominal_timing_pass=all(r['setup_ns'] >= 0 and r['hold_ns'] >= 0 and r['violations'] == 0
                                          for r in timing['views'] if r['rc_scale'] == 1.),
                  equivalence=proof['status'], cutpoint_cells=proof['cutpoint_cells'],
                  physical_cells=proof['physical_cells'], views=timing['views'],
                  evidence={str(p.relative_to(ROOT)): sha(p) for p in [
                      out / 'inputs.json', out / 'results.json', eqdir / 'results.json',
                      out / 'post_route/results.json', Path(__file__).resolve()]},
                  scope=timing['scope'])
    (out / 'acceptance.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))
    if not passed:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
