#!/usr/bin/env python3
"""Check an isolated DEF against an independently supplied netlist using ECC.

Reload the frozen original SRAM LEF. This is native LEF/DEF connectivity,
not transistor-level foundry LVS, a filled-flow checkpoint or tapeout signoff.
The reference must come from before the routing ECO, never from the candidate
DEF. Record that reference's provenance separately from this diagnostic.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]


def absolute(path):
    return (path if path.is_absolute() else ROOT / path).resolve()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    p.add_argument('--workspace', required=True)
    p.add_argument('--def-file', required=True, type=Path)
    p.add_argument('--reference-verilog', required=True, type=Path)
    p.add_argument('--top', required=True)
    p.add_argument('--tool-internal', required=True, type=Path)
    p.add_argument('--output', required=True, type=Path)
    a = p.parse_args()
    project, design, reference, internal, out = map(absolute, (
        a.project, a.def_file, a.reference_verilog, a.tool_internal, a.output))
    manifest = project / 'inputs.json'
    inputs = json.loads(manifest.read_text())
    conf_source = project / a.workspace / 'config/db_ecc.json'
    conf = json.loads(conf_source.read_text())
    original, = [Path(f) for f, h in inputs['view_sha256'].items()
                 if h == inputs['pg_access_adapter']['original_lef_sha256']]
    replaced = [f for f in conf['INPUT']['lef_paths'] if f.endswith('_ports.lef')]
    if len(replaced) != 1:
        raise ValueError('expected exactly one SRAM LEF')
    lefs = [str(original) if f == replaced[0] else f for f in conf['INPUT']['lef_paths']]
    tech = Path(conf['INPUT']['tech_lef_path'])
    for view in [tech, *map(Path, lefs)]:
        if inputs['view_sha256'].get(str(view)) != sha(view):
            raise ValueError('view differs from frozen input: ' + str(view))
    out.mkdir(parents=True, exist_ok=False)
    conf['INPUT'].update(lef_paths=lefs, def_path=str(design))
    conf['OUTPUT']['output_dir_path'] = str(out)
    config = out / 'db.json'
    config.write_text(json.dumps(conf, indent=2) + '\n')
    paths = [Path(__file__), manifest, conf_source, design, reference, config,
             tech, *map(Path, lefs)]
    record = {'scope': __doc__.strip(), 'status': 'RUNNING', 'top': a.top,
              'macro_view_role': 'original',
              'inputs': {str(f): sha(f) for f in paths}, 'calls': []}

    def save():
        (out / 'result.json').write_text(json.dumps(record, indent=2) + '\n')

    save()
    try:
        os.environ.setdefault('ECC_LOGGER_THROW_ON_ERROR', '1')
        sys.path.insert(0, str(internal))
        from ecc_tools_bin import ecc_py as ecc
        record['native_binary_sha256'] = sha(Path(ecc.__file__))

        def call(name, *args, **kwargs):
            value = getattr(ecc, name)(*args, **kwargs)
            record['calls'].append({'name': name, 'args': args, 'kwargs': kwargs,
                                    'result': value})
            save()
            if value is False:
                raise RuntimeError(name + ' failed')

        call('db_init', config_path=str(config), output_path=str(out), feature_path=str(out))
        call('tech_lef_init', str(tech))
        call('lef_init', lef_paths=lefs)
        call('def_init', def_path=str(design))
        call('lvs_verilog_init', str(reference), a.top)
        call('init_lvs', temp_directory_path=str(out / 'lvs'), thread_number=16)
        call('run_lvs')
        call('destroy_lvs')
        result = out / 'lvs/lvs_reporter/ilvs.json'
        data = json.loads(result.read_text())
        entities = {x['entity']: x for x in data['entity']}
        conn = {x['connectivity']: x for x in data['connectivity']}
        if not {'IO(without pg)', 'Instance', 'Net'} <= entities.keys():
            raise ValueError('required entity comparisons missing')
        if not {'Routing', 'Power VDD', 'Power VSS'} <= conn.keys():
            raise ValueError('required connectivity checks missing')
        if any(conn[k]['total'] <= 0 for k in ('Routing', 'Power VDD', 'Power VSS')):
            raise ValueError('empty required connectivity coverage')
        matched = all(x['difference'] == 0 for x in entities.values())
        clean = all(x['open']['count'] == x['short']['count'] == 0 and
                    x['connected']['count'] == x['total'] for x in conn.values())
        for f, expected in record['inputs'].items():
            if sha(Path(f)) != expected:
                raise ValueError('diagnostic input changed: ' + f)
        record.update(status=('NATIVE_CONNECTIVITY_CLEAN_NOT_SIGNOFF' if matched and clean
                              else 'NATIVE_CONNECTIVITY_FAILED'),
                      entity=data['entity'], connectivity=data['connectivity'],
                      entity_match=matched, connectivity_clean=clean,
                      native_report_sha256=sha(result), native_report=str(result),
                      non_routing_supply_terminal_count=len(data.get('non_routing_supply_terminals', {})))
        save()
        print(record['status'])
        print(json.dumps(record['connectivity']))
    except Exception as error:
        record.update(status='DIAGNOSTIC_FAILED_NOT_ACCEPTED', error=repr(error))
        save()
        raise


if __name__ == '__main__':
    main()
