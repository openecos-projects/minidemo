#!/usr/bin/env python3
"""Measure native per-pin SDC loading on synthetic buffer banks.

The power and STA entry points use the same netlist, views and SDC. This is a
bounded parser/runtime diagnostic, never implementation or power acceptance.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def worker(a):
    out = a.output.resolve()
    config = json.loads((out/'db.json').read_text())
    os.environ['ECC_LOGGER_THROW_ON_ERROR'] = '1'
    sys.path.insert(0, str(a.tool_internal.resolve()))
    from ecc_tools_bin import ecc_py as ecc
    record = {'native_binary_sha256': sha(Path(ecc.__file__)), 'calls': []}

    def call(name, *args, **kwargs):
        entry = {'name': name, 'started_epoch': time.time()}
        record['calls'].append(entry)
        (out/'calls.json').write_text(json.dumps(record, indent=2)+'\n')
        result = getattr(ecc, name)(*args, **kwargs)
        entry.update(result=result, ended_epoch=time.time())
        (out/'calls.json').write_text(json.dumps(record, indent=2)+'\n')
        if result is False:
            raise RuntimeError(name+' failed')

    call('db_init', config_path=str(out/'db.json'), output_path=str(out), feature_path=str(out))
    call('tech_lef_init', config['INPUT']['tech_lef_path'])
    call('lef_init', lef_paths=config['INPUT']['lef_paths'])
    call('verilog_init', str(out/'probe.v'), 'sdc_scale_probe')
    call('lib_init', lib_paths=config['INPUT']['lib_path'])
    call('sdc_init', str(out/'constraints.sdc'))
    if a.engine == 'power':
        call('init_pw', config_dict={'-temp_directory_path': str(out/'native')})
        call('destroy_pw')
    else:
        call('init_sta', config='', config_dict={
            '-temp_directory_path': str(out/'native'),
            '-output_timing_reports': '0', '-output_timing_features': '0'}, min_lib_paths=[])
        call('run_sta')
        call('destroy_sta')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reference-db', type=Path)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--tool-internal', type=Path, required=True)
    p.add_argument('--cells', type=int, default=100)
    p.add_argument('--engine', choices=['sta', 'power'], required=True)
    p.add_argument('--targets', choices=['collection', 'pattern'], default='collection')
    p.add_argument('--export-constraints', action='store_true')
    p.add_argument('--cpus', default='0-7')
    p.add_argument('--timeout', type=int, default=120)
    p.add_argument('--worker', action='store_true')
    a = p.parse_args()
    if a.worker:
        worker(a)
        return
    if not a.reference_db or a.cells <= 0:
        p.error('positive --cells and --reference-db required')
    out = a.output.resolve(); out.mkdir(parents=True, exist_ok=False)
    config = json.loads(a.reference_db.read_text())
    net = ('module sdc_scale_probe(input clk, input data_in, output ['+str(a.cells-1)+':0] data_out);\n'
           + ''.join(f'BUFX8_9TSVT u_soc_extra_{i} (.A(data_in), .Y(data_out[{i}]));\n' for i in range(a.cells))
           + 'endmodule\n')
    (out/'probe.v').write_text(net)
    body = '''create_clock -name SYS -period 10 [get_ports clk]
set selected [get_pins -hierarchical u_soc_extra_*/*]
puts "SDC_SCALE_COUNT [llength $selected]"
puts "SDC_SCALE_BEGIN [clock milliseconds]"
flush stdout
set_max_transition 0.75 $selected
puts "SDC_SCALE_END [clock milliseconds]"
flush stdout
'''
    if a.targets == 'pattern':
        body = body.replace('set_max_transition 0.75 $selected',
                            'set_max_transition 0.75 {u_soc_extra_*/*}')
    if a.export_constraints:
        body += 'write_sdc {'+str(out/'loaded.sdc')+'}\nputs SDC_EXPORT_END\nflush stdout\n'
    (out/'constraints.sdc').write_text(body)
    config['INPUT'].update(def_path='', verilog_path=str(out/'probe.v'),
                           top_module='sdc_scale_probe', sdc_path=str(out/'constraints.sdc'),
                           spef='', spef_path='')
    config['OUTPUT']['output_dir_path'] = str(out)
    (out/'db.json').write_text(json.dumps(config, indent=2)+'\n')
    views = [Path(f) for f in [config['INPUT']['tech_lef_path'],
                              *config['INPUT']['lef_paths'], *config['INPUT']['lib_path']]]
    command = ['taskset', '-c', a.cpus, sys.executable, str(Path(__file__).resolve()),
               '--worker', '--engine', a.engine, '--output', str(out),
               '--tool-internal', str(a.tool_internal.resolve())]
    record = {'scope': __doc__, 'engine': a.engine, 'cells': a.cells, 'targets': a.targets,
              'inputs': {str(f): sha(f) for f in [Path(__file__), a.reference_db,
                         out/'db.json', out/'probe.v', out/'constraints.sdc', *views]},
              'argv': command, 'timeout_seconds': a.timeout, 'status': 'RUNNING'}
    (out/'record.json').write_text(json.dumps(record, indent=2)+'\n')
    start = time.monotonic()
    with (out/'run.log').open('w') as log:
        try:
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, timeout=a.timeout)
            record['exit_code'] = result.returncode
        except subprocess.TimeoutExpired:
            record['exit_code'] = None
            record['timed_out'] = True
    text = (out/'run.log').read_text(errors='replace')
    counts = re.findall(r'SDC_SCALE_COUNT (\d+)', text)
    begin = re.findall(r'SDC_SCALE_BEGIN (\d+)', text)
    end = re.findall(r'SDC_SCALE_END (\d+)', text)
    record.update(elapsed_seconds=time.monotonic()-start, log_sha256=sha(out/'run.log'),
                  matched_pins=int(counts[0]) if len(counts) == 1 else None,
                  command_ms=int(end[0])-int(begin[0]) if len(begin) == len(end) == 1 else None,
                  errors=[x for x in text.splitlines() if re.search(r'\[ERROR\b|^Error:|Traceback', x)])
    record['exported_sdc_sha256'] = sha(out/'loaded.sdc') if (out/'loaded.sdc').is_file() else None
    export_ok = not a.export_constraints or (record['exported_sdc_sha256'] is not None and 'SDC_EXPORT_END' in text)
    record['status'] = ('MEASURED' if record.get('exit_code') == 0 and not record['errors']
                        and record['command_ms'] is not None and record['matched_pins'] == 2*a.cells
                        and export_ok
                        else 'INCOMPLETE_NOT_ACCEPTED')
    (out/'record.json').write_text(json.dumps(record, indent=2)+'\n')
    print(json.dumps({k: record[k] for k in ['engine', 'cells', 'status', 'matched_pins', 'command_ms']}))


if __name__ == '__main__':
    main()
