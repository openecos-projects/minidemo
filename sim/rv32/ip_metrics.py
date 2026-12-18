"""Compare reports produced at the same implementation boundary, without running physical tools."""
import json
import math
import hashlib
import re
from pathlib import Path

from build import sha
from ip_contract import require

BASELINE = Path(__file__).resolve().parents[2]/'backend/ics55_main/results.json'
CORNERS = {'tt', 'ss125', 'ssm40', 'ff125', 'ffm40'}


def delta(old, new):
    require(all(type(v) in (float, int) and math.isfinite(v) for v in (old, new)), 'Invalid metric')
    return {'reference': old, 'candidate': new, 'delta': round(new-old, 8)}


def compare_benchmark(reference, measured, image):
    ref = reference['benchmark_comparison']
    work = ref['identical_workloads']
    require(measured['status'] == 'PASS_REFERENCE_RESULTS' and
            (measured['sys_mhz'], measured['spi_mhz']) == (100, 50), 'Benchmark configuration')
    require(work and work.keys() == measured['workloads'].keys(), 'Benchmark coverage')
    require(ref['benchmark_image_sha256'] == sha(image) == measured['evidence'][str(image)], 'Benchmark image')
    result = {}
    for name, row in work.items():
        actual = measured['workloads'][name]
        require(row['value'] == actual['value'], f'Benchmark result {name}')
        result[name] = {k: delta(row[k], actual[k]) for k in ('cycles', 'retired')}
    host = ref[reference['acceptance_run']]['benchmark_host']
    return {'workloads': result, 'host': {k: delta(host[k], measured['host'][k]) for k in host}}


def compare_views(old, new):
    def index(rows):
        by_corner = {r['corner']: r for r in rows}
        require(len(rows) == len(CORNERS) and by_corner.keys() == CORNERS, 'Missing or duplicate PVT view')
        return by_corner
    a, b = index(old), index(new)
    return {corner: {k: delta(a[corner][k], b[corner][k]) for k in ('setup_ns','hold_ns','violations')}
            for corner in sorted(CORNERS)}


def compare_route(old, new):
    for key in ('pdk_commit', 'library_sha256', 'tool_sha256'):
        require(old[key] and old[key] == new[key], f'Incompatible {key}')
    for file in ('backend/rv32/sta.sdc', 'backend/rv32/chip_sta.sdc'):
        require(old['timing_inputs'][file] == new['timing_inputs'][file], f'Changed constraints {file}')
    require(old['physical']['rc_model'] == new['physical']['rc_model'], 'Incompatible RC model')

    def views(data):
        phy = data['physical']
        require(phy['routed'] is True and phy['target_period_ns'] == 10 and
                set(phy['required_corners']) == CORNERS, 'Expected 100 MHz internal route')
        return [dict(r, violations=r['violation_report_entries']) for r in data['post_route_sta']
                if r['period_ns'] == 10]
    return {
        'source_commits': [r['source_base_commit'] for r in (old, new)],
        'scope': old['physical']['rc_model'],
        'physical': {k: delta(old['physical'][k], new['physical'][k])
                     for k in ('area_um2','instances','missing_nets','drc_count')},
        'views': compare_views(views(old), views(new)),
        'power': 'NOT_MEASURED',
    }


def compare_standalone(old, new):
    # Each member is one width/latency candidate, as in the ROM table evaluation.
    require(old['configuration'] and old['configuration'] == new['configuration'], 'Different IP test conditions')
    config = old['configuration']
    for key in ('top','pdk_commit','library_sha256','tool_sha256','constraints_sha256','period_ns'):
        require(config[key], f'Missing {key}')
    require(config['period_ns'] == 10, 'Expected 100 MHz IP target')
    return {'configuration': config, 'views': compare_views(old['views'], new['views']),
            'area_um2': delta(old['area_um2'], new['area_um2']),
            'cells': delta(old['cells'], new['cells']), 'power': 'NOT_MEASURED'}


def load_report(path, kind):
    row = json.loads(path.read_text())
    if kind == 'route' or 'configuration' in row:
        return row
    # Read the native standalone PPA directory layout from ip/bootrom/sim/ppa.py.
    folder = path.parent
    inputs = json.loads((folder/'inputs.json').read_text())
    for item, digest in inputs['inputs'].items():
        require(sha(item) == digest, f'Changed evaluation input {item}')
    tools = {Path(p).name: h for p,h in inputs['inputs'].items() if Path(p).name in ('yosys','sta','ppa.py')}
    require(len(tools) == 3, 'Expected synthesis, STA and evaluation drivers')
    libs, settings = {}, set()
    for corner in CORNERS:
        script = (folder/f'{corner}.tcl').read_text()
        lib, netlist, constraints = script.split('\n', 2)
        require(lib.startswith('read_liberty {') and lib.endswith('}') and
                netlist.startswith('read_verilog {'), f'Unexpected STA inputs {corner}')
        libs[corner] = inputs['inputs'][lib[len('read_liberty {'):-1]]
        settings.add(constraints)
    require(len(settings) == 1, 'Different corner constraints')
    text = settings.pop()
    match = re.match(r'link_design (\w+)\ncreate_clock -name SYS -period ([\d.]+) ', text)
    require(match, 'Expected a SYS clock and a linked top')
    row['configuration'] = dict(top=match[1], period_ns=float(match[2]), pdk_commit=inputs['pdk_commit'],
                                tool_sha256=tools, library_sha256=libs,
                                constraints_sha256=hashlib.sha256(text.encode()).hexdigest())
    return row


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=('route','standalone'))
    parser.add_argument('reference', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    compare = compare_route if args.kind == 'route' else compare_standalone
    result = compare(load_report(args.reference, args.kind), load_report(args.candidate, args.kind))
    result['report_sha256'] = [sha(args.reference), sha(args.candidate)]
    print(json.dumps(result, indent=2, allow_nan=False))
