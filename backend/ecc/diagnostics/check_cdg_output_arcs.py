#!/usr/bin/env python3
"""Compare CDG conditional/default output arcs on identical cell-only circuits.

Run using ECC's bundled Python. The default-arc subtraction case uses a private
diagnostic library copy only; it is never a PDK replacement or signoff input.
No implementation workspace or released library is modified.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def remove_default_arc(text):
    def span(start):
        pos = text.index('{', start) + 1
        depth = 1
        while depth:
            depth += (text[pos] == '{') - (text[pos] == '}')
            pos += 1
        return start, pos
    cell = span(text.index('cell (PDBSDU)'))
    pin = span(text.index('pin (PAD)', cell[0]))
    if pin[1] >= cell[1]:
        raise ValueError('PAD pin is outside PDBSDU')
    defaults = []
    conditional = 0
    for match in re.finditer(r'timing\s*\(\s*\)\s*\{', text[pin[0]:pin[1]]):
        start, end = span(pin[0]+match.start())
        block = text[start:end]
        if re.search(r'related_pin\s*:\s*"A";', block):
            if re.search(r'\bwhen\s*:', block):
                conditional += 1
            else:
                defaults.append((start, end))
    if len(defaults) != 1 or conditional != 8:
        raise ValueError('expected eight conditional A-to-PAD arcs and one default')
    start, end = defaults[0]
    return text[:start]+text[end:], text[start:end], [start, end]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference-workspace', type=Path, required=True)
    parser.add_argument('--tool-internal', type=Path, required=True)
    parser.add_argument('--opensta', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    ws, out = args.reference_workspace.resolve(), args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    db = json.loads((ws/'config/db_ecc.json').read_text())
    sta = json.loads((ws/'config/sta_ecc.json').read_text())
    libs = next(v['path'] for v in sta['liberty'] if v['corner'] == 'MAX')
    ios = [Path(v) for v in libs if '/IP/IO/liberty/' in v]
    if len(ios) != 1:
        raise ValueError('expected one CDG IO library')
    io = ios[0]
    views = [Path(v) for v in [db['INPUT']['tech_lef_path'], *db['INPUT']['lef_paths'], *libs]]
    manifest = json.loads((ws.parent/'inputs.json').read_text())
    for view in views:
        if sha(view) != manifest['view_sha256'][str(view)]:
            raise ValueError('unfrozen input: '+str(view))
    modified, removed, span = remove_default_arc(io.read_text())
    modified_lib = out/'diagnostic_without_default.lib'
    modified_lib.write_text(modified)
    (out/'omitted_default_arc.txt').write_text(removed)
    worker = Path(__file__).with_name('check_generated_input_latency.py').resolve()
    record = {'scope': __doc__.strip(), 'script_sha256': sha(Path(__file__)),
              'worker_sha256': sha(worker), 'opensta_sha256': sha(args.opensta.resolve()),
              'source_sha': manifest['source_sha'], 'view_sha256': {str(v): sha(v) for v in views},
              'diagnostic_subtraction': {'original_sha256': sha(io), 'modified_sha256': sha(modified_lib),
                                         'removed_sha256': sha(out/'omitted_default_arc.txt'), 'byte_span': span},
              'cases': {}}
    experiments = [('ties_110_5pf', '110', 5.0, False, False),
                   ('explicit_110_5pf', '110', 5.0, True, False),
                   ('ties_000_5pf', '000', 5.0, False, False),
                   ('ties_111_5pf', '111', 5.0, False, False),
                   ('no_default_110_5pf', '110', 5.0, False, True),
                   ('inrange_110_20pf', '110', 20.0, False, False)]
    for name, bits, load, explicit, subtract in experiments:
        design = out/name
        case = design/'run'
        case.mkdir(parents=True)
        controls = ','.join(f'.S{i}({"hi" if bit == "1" else "lo"})' for i, bit in enumerate(bits))
        net = design/'probe.v'
        net.write_text('module generated_input_probe(input clk, input miso, output spi_sck, output sampled);\n'
                       'wire hi, lo;\nTIEHIX1_9TSVT high_tie (.Y(hi));\nTIELOX1_9TSVT low_tie (.Y(lo));\n'
                       'PDBSDU pad (.A(miso),.PAD(spi_sck),.C(),.IE(lo),.OE(hi),.PU(lo),.PD(lo),.ST(lo),'
                       + controls+');\nassign sampled=hi;\nendmodule\n')
        sdc = case/'constraints.sdc'
        sdc.write_text('create_clock -name SYS -period 20 [get_ports clk]\n'
                       'set_input_delay 0 -max -clock SYS [get_ports miso]\n'
                       'set_input_delay 0 -min -clock SYS [get_ports miso]\n'
                       'set_output_delay 0 -max -clock SYS [get_ports spi_sck]\n'
                       'set_output_delay 0 -min -clock SYS [get_ports spi_sck]\n'
                       'set_input_transition 0.1 [get_ports miso]\n'
                       f'set_load {load} [get_ports spi_sck]\n'
                       + ('set_case_analysis 1 [get_pins {pad/OE pad/S0 pad/S1}]\n'
                          'set_case_analysis 0 [get_pins {pad/IE pad/PU pad/PD pad/ST pad/S2}]\n' if explicit else ''))
        selected_libs = [str(modified_lib) if subtract and Path(v) == io else v for v in libs]
        config = json.loads(json.dumps(db))
        config['INPUT'].update(lib_path=selected_libs, verilog_path=str(net), top_module='generated_input_probe',
                               def_path='', spef_path='', sdc_path=str(sdc))
        config['OUTPUT']['output_dir_path'] = str(case)
        conf = case/'db.json'
        conf.write_text(json.dumps(config, indent=2)+'\n')
        tcl = case/'opensta.tcl'
        tcl.write_text('\n'.join('read_liberty {'+v+'}' for v in selected_libs)
                       + f'\nread_verilog {{{net}}}\nlink_design generated_input_probe\nsource {{{sdc}}}\n'
                       'report_checks -from [get_ports miso] -to [get_ports spi_sck] -path_delay min_max '
                       '-format full_clock_expanded -fields {slew cap} -digits 9\nexit\n')
        entry = {'drive_select_S0_S1_S2': bits, 'load_pf': load, 'case_analysis': explicit,
                 'modified_diagnostic_library': subtract, 'inputs': {str(v): sha(v) for v in [net, sdc, conf, tcl]},
                 'commands': []}
        commands = [('ecc', [sys.executable, str(worker), '--worker', '--tool-internal',
                             str(args.tool_internal.resolve()), '--output', str(case)]),
                    ('opensta', [str(args.opensta.resolve()), '-exit', str(tcl)])]
        for engine, command in commands:
            log = case/(engine+'.log')
            with log.open('w') as stream:
                run = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT)
            errors = [v for v in log.read_text(errors='replace').splitlines()
                      if re.search(r'^Error:|^ValueError:|^RuntimeError:|\[ERROR\b', v)]
            entry['commands'].append({'engine': engine, 'argv': command, 'exit_code': run.returncode,
                                      'errors': errors, 'log_sha256': sha(log)})
            record['cases'][name] = entry
            (out/'record.json').write_text(json.dumps(record, indent=2)+'\n')
            if run.returncode or errors:
                raise SystemExit('Diagnostic failed; inspect '+str(log))
        native = json.loads((case/'native/timing_reporter/timing_paths.json').read_text())
        entry['native_arrival_ns'] = {v['analysis_type']: v['arrival_ns'] for v in native['paths']
                                       if v['start_point'] == 'miso' and v['end_point'] == 'spi_sck'}
        report = (case/'opensta.log').read_text()
        entry['opensta_arrival_ns'] = {}
        for block in report.split('Startpoint:')[1:]:
            if 'Endpoint: spi_sck ' in block:
                delay = re.search(r'Path Type: (min|max)', block)[1]
                entry['opensta_arrival_ns'][delay] = float(re.search(r'([\d.]+)\s+data arrival time', block)[1])
        if set(entry['native_arrival_ns']) != {'setup', 'hold'} or set(entry['opensta_arrival_ns']) != {'min', 'max'}:
            raise ValueError('missing requested path')
        (out/'record.json').write_text(json.dumps(record, indent=2)+'\n')
        print(name, entry['native_arrival_ns'], entry['opensta_arrival_ns'], flush=True)
    if any(sha(v) != record['view_sha256'][str(v)] for v in views):
        raise ValueError('original input changed')
    record['status'] = 'COMPLETED_DIAGNOSTIC_ONLY'
    (out/'record.json').write_text(json.dumps(record, indent=2)+'\n')


if __name__ == '__main__':
    main()
