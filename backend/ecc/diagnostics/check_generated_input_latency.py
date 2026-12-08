#!/usr/bin/env python3
"""Compare generated-clock I/O timing on one small, identical mapped circuit.

This isolates STA semantics; it is not a replacement for SoC signoff. No wire
parasitics are used in this probe, so both engines see the same cell loads.
Run with the Python interpreter bundled with ECC.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def worker(args):
    out = args.output.resolve()
    config = json.loads((out / 'db.json').read_text())
    sys.path.insert(0, str(args.tool_internal.resolve()))
    os.environ.setdefault('ECC_LOGGER_THROW_ON_ERROR', '1')
    from ecc_tools_bin import ecc_py as ecc
    calls = []

    def call(name, *pos, **kw):
        result = getattr(ecc, name)(*pos, **kw)
        calls.append({'name': name, 'positional': list(pos), 'args': kw, 'result': result})
        if result is False:
            raise RuntimeError(name + ' failed')

    call('db_init', config_path=str(out / 'db.json'), output_path=str(out), feature_path=str(out))
    call('tech_lef_init', config['INPUT']['tech_lef_path'])
    call('lef_init', lef_paths=config['INPUT']['lef_paths'])
    call('verilog_init', str(out.parent / 'probe.v'), 'generated_input_probe')
    call('lib_init', lib_paths=config['INPUT']['lib_path'])
    call('sdc_init', str(out / 'constraints.sdc'))
    # A cell-only diagnostic has no SPEF. The native parser rejects an empty
    # filename; leave the database's parasitic input unset instead.
    call('init_sta', config='', config_dict={
        '-temp_directory_path': str(out / 'native'),
        '-output_timing_reports': '1', '-output_timing_features': '1',
        '-timing_path_limit': '20', '-max_paths': '1000'}, min_lib_paths=[])
    call('run_sta')
    call('destroy_sta')
    (out / 'native_calls.json').write_text(json.dumps({
        'native_binary_sha256': sha(Path(ecc.__file__)), 'calls': calls}, indent=2) + '\n')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--reference-workspace', type=Path)
    p.add_argument('--tool-internal', type=Path, required=True)
    p.add_argument('--opensta', type=Path)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--worker', action='store_true')
    p.add_argument('--include-output-probe', action='store_true',
                   help='Add a falling-edge MOSI register referenced to the generated output clock')
    p.add_argument('--cases', nargs='+', choices=['ideal', 'propagated', 'explicit_reference', 'driver_reference'],
                   default=['ideal', 'propagated', 'explicit_reference', 'driver_reference'])
    args = p.parse_args()
    if args.worker:
        worker(args)
        return
    if not args.reference_workspace or not args.opensta:
        p.error('--reference-workspace and --opensta are required')
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    reference = args.reference_workspace.resolve()
    db = json.loads((reference / 'config/db_ecc.json').read_text())
    libs = json.loads((reference / 'config/sta_ecc.json').read_text())['liberty'][0]['path']
    net = out / 'probe.v'
    net.write_text('''module generated_input_probe(input clk, input miso,
    output spi_sck, output sampled);
  wire c0, c1, c2, cn, q;
  BUFX8_9TSVT b0 (.A(clk), .Y(c0));
  BUFX8_9TSVT b1 (.A(c0), .Y(c1));
  BUFX8_9TSVT b2 (.A(c1), .Y(c2));
  INVX1_9TSVT inv (.A(q), .Y(cn));
  DFFNQX1_9TSVT divider (.CKN(c2), .D(cn), .Q(q));
  BUFX8_9TSVT sck_buffer (.A(q), .Y(spi_sck));
  DFFNQX1_9TSVT capture (.CKN(c2), .D(miso), .Q(sampled));
endmodule
''')
    if args.include_output_probe:
        net.write_text(net.read_text().replace('output spi_sck, output sampled',
                                               'output spi_sck, output sampled, output mosi')
                       .replace('endmodule', '  DFFNQX1_9TSVT launch (.CKN(c2), .D(miso), .Q(mosi));\nendmodule'))
    common = '''create_clock -name SYS -period 10 [get_ports clk]
create_generated_clock -name SPI_SCK -source [get_ports clk] -edges {2 4 6} [get_ports spi_sck]
set_clock_uncertainty -setup 0.20 [all_clocks]
set_clock_uncertainty -hold 0.10 [all_clocks]
set_clock_transition 0.10 [all_clocks]
set_input_transition 0.10 [get_ports {clk miso}]
set_input_delay 8.1 -max -clock SPI_SCK -clock_fall [get_ports miso]
set_input_delay -0.1 -min -clock SPI_SCK -clock_fall [get_ports miso]
set_multicycle_path -setup 2 -end -from [get_ports miso]
set_multicycle_path -hold 1 -end -from [get_ports miso]
set_output_delay 0.5 -max -clock SYS [get_ports sampled]
set_output_delay 0.0 -min -clock SYS [get_ports sampled]
set_load 0.05 [get_ports {spi_sck sampled}]
'''
    if args.include_output_probe:
        common += '''set_output_delay 5.1 -max -clock SPI_SCK [get_ports mosi]
set_output_delay -5.1 -min -clock SPI_SCK [get_ports mosi]
set_multicycle_path -hold 1 -start -from [get_clocks SYS] -to [get_ports mosi]
set_load 0.05 [get_ports mosi]
'''
    record = {'scope': 'STA semantic diagnostic; cell-only parasitics; not SoC acceptance',
              'script_sha256': sha(Path(__file__)), 'netlist_sha256': sha(net),
              'include_output_probe': args.include_output_probe,
              'opensta_binary_sha256': sha(args.opensta.resolve()),
              'view_sha256': {v: sha(Path(v)) for v in [db['INPUT']['tech_lef_path'],
                                *db['INPUT']['lef_paths'], *libs]}, 'cases': {}}
    for mode in args.cases:
        case = out / mode
        case.mkdir()
        sdc = case / 'constraints.sdc'
        constraint = common
        if mode == 'explicit_reference':
            constraint = constraint.replace('-clock SPI_SCK -clock_fall',
                                            '-clock SPI_SCK -clock_fall -reference_pin [get_ports spi_sck]')
        if mode == 'driver_reference':
            constraint = constraint.replace('-clock SPI_SCK -clock_fall',
                                            '-clock SPI_SCK -clock_fall -reference_pin [get_pins sck_buffer/Y]')
        sdc.write_text(constraint + ('set_propagated_clock [all_clocks]\n' if mode != 'ideal' else ''))
        config = json.loads(json.dumps(db))
        config['INPUT'].update(lib_path=libs, verilog_path=str(net), top_module='generated_input_probe',
                               def_path='', spef_path='', sdc_path=str(sdc))
        config['OUTPUT']['output_dir_path'] = str(case)
        (case / 'db.json').write_text(json.dumps(config, indent=2) + '\n')
        tcl = '\n'.join('read_liberty {' + lib + '}' for lib in libs)
        tcl += f'\nread_verilog {{{net}}}\nlink_design generated_input_probe\nsource {{{sdc}}}\n'
        tcl += 'report_checks -from [get_ports miso] -path_delay min_max -format full_clock_expanded -digits 9\n'
        if args.include_output_probe:
            tcl += 'report_checks -to [get_ports mosi] -path_delay min_max -format full_clock_expanded -digits 9\n'
        tcl += 'exit\n'
        (case / 'opensta.tcl').write_text(tcl)
        result = {'constraint_sha256': sha(sdc), 'db_sha256': sha(case / 'db.json'), 'commands': []}
        commands = [('ecc', [sys.executable, str(Path(__file__).resolve()), '--worker',
                            '--tool-internal', str(args.tool_internal.resolve()), '--output', str(case)]),
                    ('opensta', [str(args.opensta.resolve()), '-exit', str(case / 'opensta.tcl')])]
        for engine, command in commands:
            log = case / (engine + '.log')
            with log.open('w') as f:
                proc = subprocess.run(command, stdout=f, stderr=subprocess.STDOUT, timeout=180)
            text = log.read_text(errors='replace')
            errors = re.findall(r'^(?:Error:|ValueError:|RuntimeError:).*', text, re.M)
            if engine == 'opensta' and 'Startpoint: miso ' not in text:
                errors.append('No input timing path was reported')
            if engine == 'opensta' and args.include_output_probe and 'Endpoint: mosi ' not in text:
                errors.append('No output timing path was reported')
            result['commands'].append({'engine': engine, 'argv': command, 'returncode': proc.returncode,
                                       'log_sha256': sha(log), 'error_lines': errors})
        record['cases'][mode] = result
        (out / 'result.json').write_text(json.dumps(record, indent=2) + '\n')
        print(mode, [(c['engine'], c['returncode'], len(c['error_lines'])) for c in result['commands']], flush=True)
    if any(c['returncode'] or c['error_lines'] for r in record['cases'].values() for c in r['commands']):
        raise SystemExit('At least one engine failed; inspect result.json before interpreting timing')


if __name__ == '__main__':
    main()
