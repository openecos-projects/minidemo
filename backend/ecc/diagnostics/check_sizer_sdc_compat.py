#!/usr/bin/env python3
"""Exercise both SDC branches and detect aborted constraint loading.

Uses an existing generated-clock cell probe as an immutable input. Results are
component diagnostics, not SoC timing or implementation acceptance.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'backend/ecc'))
from sdc_compat import conservative_sizer_slew


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reference', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--tool-python', type=Path, required=True)
    p.add_argument('--tool-internal', type=Path, required=True)
    p.add_argument('--openroad', type=Path, required=True)
    p.add_argument('--cpus', default='0-7')
    a = p.parse_args()
    out = a.output.resolve(); out.mkdir(parents=True, exist_ok=False)
    reference = a.reference.resolve()
    original_netlist = reference/'probe.v'
    original_sdc = reference/'propagated/constraints.sdc'
    original_db = reference/'propagated/db.json'
    inputs = [original_netlist, original_sdc, original_db, Path(__file__),
              ROOT/'backend/ecc/sdc_compat.py',
              ROOT/'backend/ecc/diagnostics/check_generated_input_latency.py']
    fingerprints = {str(f): sha(f) for f in inputs}
    (out/'probe.v').write_bytes(original_netlist.read_bytes())
    line = 'set_max_transition 0.75 [get_pins -hierarchical {capture/D launch/D}]'
    source = original_sdc.read_text()+line+'\nset_max_fanout 16 [current_design]\nputs "ECC_SDC_END_REACHED"\n'
    record = {'scope': 'SDC component compatibility only; not SoC signoff',
              'inputs': fingerprints, 'cases': {}, 'status': 'RUNNING'}
    for mode in ['baseline', 'compatible']:
        d = out/mode; d.mkdir()
        body = source if mode == 'baseline' else conservative_sizer_slew(source, pin_command=line)
        (d/'constraints.sdc').write_text(body)
        conf = json.loads(original_db.read_text())
        conf['INPUT'].update(verilog_path=str(out/'probe.v'), sdc_path=str(d/'constraints.sdc'))
        conf['OUTPUT']['output_dir_path'] = str(d)
        (d/'db.json').write_text(json.dumps(conf, indent=2)+'\n')
        tcl = 'read_lef {'+conf['INPUT']['tech_lef_path']+'}\n'
        tcl += ''.join('read_lef {'+f+'}\n' for f in conf['INPUT']['lef_paths'])
        tcl += ''.join('read_liberty {'+f+'}\n' for f in conf['INPUT']['lib_path'])
        tcl += ('read_verilog {'+str(out/'probe.v')+'}\nlink_design generated_input_probe\nsource {'+
                str(d/'constraints.sdc')+'}\nreport_checks -path_delay min_max -format full_clock_expanded -digits 9\n'+
                'report_check_types -max_fanout -violators\nexit\n')
        (d/'openroad.tcl').write_text(tcl)
        commands = {
            'ecc': [str(a.tool_python.resolve()), str(ROOT/'backend/ecc/diagnostics/check_generated_input_latency.py'),
                    '--worker', '--tool-internal', str(a.tool_internal.resolve()), '--output', str(d)],
            'openroad': [str(a.openroad.resolve()), '-exit', str(d/'openroad.tcl')]}
        results = {}
        for engine, command in commands.items():
            command = ['taskset', '-c', a.cpus]+command
            with (d/(engine+'.log')).open('w') as log:
                result = subprocess.run(command, cwd=d, stdout=log, stderr=subprocess.STDOUT)
            text = (d/(engine+'.log')).read_text(errors='replace')
            results[engine] = {'command': command, 'exit_code': result.returncode,
                               'errors': [x for x in text.splitlines() if re.search(r'\[ERROR\b|^Error:', x)],
                               'end_reached': 'ECC_SDC_END_REACHED' in text,
                               'scope': re.findall(r'ECC_SLEW_SCOPE (?:original_native_pin_target|conservative_global_implementation)\b', text),
                               'log_sha256': sha(d/(engine+'.log'))}
        record['cases'][mode] = results
        (out/'record.json').write_text(json.dumps(record, indent=2)+'\n')
    baseline = record['cases']['baseline']; compatible = record['cases']['compatible']
    assert baseline['openroad']['exit_code'] != 0 and baseline['openroad']['errors']
    assert not baseline['openroad']['end_reached']
    for result in [baseline['ecc'], compatible['ecc'], compatible['openroad']]:
        assert result['exit_code'] == 0 and not result['errors'] and result['end_reached']
    assert compatible['ecc']['scope'] == ['ECC_SLEW_SCOPE original_native_pin_target']
    assert compatible['openroad']['scope'] == ['ECC_SLEW_SCOPE conservative_global_implementation']
    equal = {}
    for name in ['qor_summary.json', 'timing_paths.json']:
        left = out/'baseline/native/timing_reporter'/name
        right = out/'compatible/native/timing_reporter'/name
        assert left.read_bytes() == right.read_bytes(), name
        equal[name] = sha(left)
    assert all(sha(Path(f)) == value for f, value in fingerprints.items())
    record.update(status='COMPONENT_CHECK_PASS', native_timing_byte_identical=equal)
    (out/'record.json').write_text(json.dumps(record, indent=2)+'\n')
    print(record['status'])


if __name__ == '__main__':
    main()
