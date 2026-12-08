#!/usr/bin/env python3
"""Run the released native router on a fixed placement with explicit layers.

An isolated component experiment, not a workflow or signoff pass. Never changes
its source workspace. The candidate requires full downstream checks.
"""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import sys


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_def(path):
    return gzip.open(path, 'rt').read() if path.suffix == '.gz' else path.read_text()


def physical_signature(text):
    def section(name):
        result = re.search(r'(?ms)^'+name+r' \d+\s*;\n(.*?)^END '+name+r'\s*$', text)
        if not result:
            raise ValueError('missing DEF section: '+name)
        return result.group(1)
    components = {}
    for entry in section('COMPONENTS').split(';'):
        if not entry.strip():
            continue
        tokens = entry.split()
        if len(tokens) < 3 or tokens[0] != '-':
            raise ValueError('unreviewed component syntax: '+entry[:150])
        if tokens[1] in components:
            raise ValueError('duplicate component')
        # Preserve every master, placement and attribute token, including SOURCE.
        components[tokens[1]] = tokens[2:]
    endpoints = {}
    for entry in section('NETS').split(';'):
        if not entry.strip():
            continue
        header = re.split(r'\+\s+(?:ROUTED|FIXED|COVER|USE)\b', entry, 1)[0]
        m = re.match(r'\s*-\s+(\S+)\s*(.*)', header, re.S)
        if not m:
            raise ValueError('unreviewed net header')
        pairs = re.findall(r'\(\s*(\S+)\s+(\S+)\s*\)', m[2])
        residue = re.sub(r'\(\s*(\S+)\s+(\S+)\s*\)', '', m[2]).strip()
        if residue or m[1] in endpoints:
            raise ValueError('unreviewed or duplicate net endpoints')
        endpoints[m[1]] = sorted(pairs)
    return {'components': components, 'endpoints': endpoints,
            'specialnets': ' '.join(section('SPECIALNETS').split()),
            'pins': ' '.join(section('PINS').split())}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workspace', type=Path, required=True)
    p.add_argument('--tool-internal', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--bottom', choices=['MET1', 'MET2', 'MET3'], required=True)
    p.add_argument('--top', choices=['MET5', 'T4M2'], required=True)
    p.add_argument('--export-intermediate', action='store_true',
                   help='Export native intermediate geometry for failure diagnosis; no rule or stop-limit change')
    a = p.parse_args(); ws = a.workspace.resolve(); out = a.output.resolve()
    stage = ws/'11_timing_optimization_sizer'
    source_def, = (stage/'output').glob('*_timing_optimization.def.gz')
    source_v = source_def.with_name(source_def.name.replace('.def.gz', '.v.gz'))
    source_db = ws/'config/db_ecc.json'; source_rt = ws/'config/routing_ecc.json'
    before = physical_signature(read_def(source_def))
    out.mkdir(parents=True, exist_ok=False)
    (out/'driver_snapshot.py').write_bytes(Path(__file__).read_bytes())
    db = json.loads(source_db.read_text()); db['INPUT']['def_path'] = str(source_def)
    db['OUTPUT']['output_dir_path'] = str(out)
    rt = json.loads(source_rt.read_text()); rt['RT'].update({'-temp_directory_path': str(out/'rt'),
                 '-bottom_routing_layer': a.bottom, '-top_routing_layer': a.top})
    if a.export_intermediate:
        rt['RT']['-output_inter_result'] = '1'
    assert rt['RT']['-enable_timing'] == '0', 'timing-driven run requires STA initialization'
    db_path = out/'db.json'; rt_path = out/'routing.json'
    db_path.write_text(json.dumps(db, indent=2)+'\n'); rt_path.write_text(json.dumps(rt, indent=2)+'\n')
    record = {'scope': 'Fixed-placement native routing component experiment; no final acceptance',
              'status': 'RUNNING', 'argv': sys.argv,
              'inputs': {str(f): sha(f) for f in [out/'driver_snapshot.py', source_def, source_v, source_db, source_rt]},
              'parameters': rt, 'config_sha256': sha(rt_path),
              'views': {str(f): sha(f) for f in [db['INPUT']['tech_lef_path']]+db['INPUT']['lef_paths']},
              'calls': []}
    def save():
        (out/'record.json').write_text(json.dumps(record, indent=2)+'\n')
    save()
    os.chdir(out)
    try:
        os.environ.setdefault('ECC_LOGGER_THROW_ON_ERROR', '1')
        sys.path.insert(0, str(a.tool_internal.resolve()))
        from ecc_tools_bin import ecc_py as ecc
        record['native_binary_sha256'] = sha(ecc.__file__)
        def call(name, *args, **kwargs):
            result = getattr(ecc, name)(*args, **kwargs)
            record['calls'].append({'name': name, 'args': args, 'kwargs': kwargs, 'result': result})
            save()
            if result is False:
                raise RuntimeError(name+' failed')
        call('db_init', config_path=str(db_path), output_path=str(out), feature_path=str(out))
        call('tech_lef_init', str(db['INPUT']['tech_lef_path']))
        call('lef_init', lef_paths=db['INPUT']['lef_paths'])
        call('def_init', def_path=str(source_def))
        call('init_rt', config=str(rt_path)); call('run_rt'); call('destroy_rt')
        candidate = out/'candidate.def.gz'; call('def_save', def_name=str(candidate))
        after = physical_signature(read_def(candidate))
        assert before == after, 'router changed placement, endpoints, PG or pins'
        assert all(sha(Path(f)) == h for f, h in record['inputs'].items())
        record.update(status='ROUTED_COMPONENT_REQUIRES_DOWNSTREAM_CHECKS', candidate_sha256=sha(candidate),
                      placement_endpoints_pg_and_pins_identical=True,
                      counts={'instances':len(before['components']), 'nets':len(before['endpoints'])})
        save(); print(record['status'])
    except Exception as error:
        record.update(status='FAILED_NOT_ACCEPTED', error=repr(error)); save(); raise


if __name__ == '__main__':
    main()
