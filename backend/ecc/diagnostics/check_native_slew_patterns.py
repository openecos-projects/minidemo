#!/usr/bin/env python3
"""Compare effective native slew targets on an actual routed design.

Run with ECC's bundled Python. This component diagnostic preserves the
formal workspace, checks exact target parity, and records all input hashes.
It does not replace ECC's workflow/signoff status.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time
import tomllib

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT/'backend/ecc'))
from native_slew_patterns import native_pattern_slew, exported_slew_targets, PATTERNS


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    p.add_argument('--workspace', required=True)
    p.add_argument('--engine', choices=['power', 'sta'], required=True)
    p.add_argument('--mode', choices=['original', 'pattern'], default='pattern')
    p.add_argument('--tool-internal', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    project = a.project.resolve(); ws = project/a.workspace
    manifest = project/'inputs.json'; inputs = json.loads(manifest.read_text())
    source_db = ws/'config/db_ecc.json'; db = json.loads(source_db.read_text())
    sta_path = ws/'config/sta_ecc.json'; sta = json.loads(sta_path.read_text())
    libs = next(v['path'] for v in sta['liberty'] if v['corner'] == 'TYP')
    design = tomllib.loads((project/'ecc.toml').read_text())['design']
    layout = ws/'13_filler_ecc/output'/(design['name']+'_filler.def.gz')
    spef = ws/'18_rcx_ecc/output'/(design['top']+'_TYPICAL_25C.spef')
    entries = list((ws/'origin/post_CTS').glob('*.ecc.tcl'))
    if len(entries) != 1:
        raise ValueError('expected exactly one post-CTS SDC entry')
    entry = entries[0]
    sources = re.findall(r'^source "([^"\n]+)"$', entry.read_text(), re.M)
    if len(sources) != 1:
        raise ValueError('expected one frozen SDC body')
    body = Path(sources[0]); source = body.read_text()
    if sha(body) != inputs['mapped_constraint_sha256']:
        raise ValueError('source SDC differs from the frozen manifest')
    views = [Path(x) for x in [db['INPUT']['tech_lef_path'], *db['INPUT']['lef_paths'], *libs]]
    for path in views:
        if sha(path) != inputs['view_sha256'][str(path)]:
            raise ValueError('changed view: '+str(path))
    adapted = native_pattern_slew(source)  # Validate both modes identically.
    out = a.output.resolve(); out.mkdir(parents=True, exist_ok=False)
    frozen = out/'constraints.sdc'
    frozen.write_text(adapted if a.mode == 'pattern' else source)
    target_list = out/'expected_pins.txt'; exported = out/'loaded.sdc'
    script = entry.read_text().replace(str(body), str(frozen))
    script += '\nset minidemo_expected [get_pins -hierarchical '+PATTERNS+']\n'
    script += 'set minidemo_fd [open {'+str(target_list)+'} w]\n'
    script += 'foreach minidemo_pin $minidemo_expected {puts $minidemo_fd $minidemo_pin}\nclose $minidemo_fd\n'
    script += 'write_sdc {'+str(exported)+'}\nputs MINIDEMO_SDC_LOADED\nflush stdout\n'
    script_path = out/'entry.tcl'; script_path.write_text(script)
    db['INPUT'].update(def_path=str(layout))
    db['OUTPUT']['output_dir_path'] = str(out)
    conf = out/'db.json'; conf.write_text(json.dumps(db, indent=2)+'\n')
    paths = [Path(__file__), ROOT/'backend/ecc/native_slew_patterns.py', manifest, source_db,
             sta_path, layout, spef, body, entry, conf, frozen, script_path, *views]
    fingerprints = {str(v): sha(v) for v in paths}
    record = {'scope': __doc__, 'engine': a.engine, 'mode': a.mode,
              'source_sha': inputs['source_sha'], 'inputs': fingerprints,
              'calls': [], 'status': 'RUNNING_NOT_ACCEPTED'}
    rec = out/'record.json'
    def save():
        rec.write_text(json.dumps(record, indent=2)+'\n')
    os.environ['ECC_LOGGER_THROW_ON_ERROR'] = '1'
    sys.path.insert(0, str(a.tool_internal.resolve()))
    from ecc_tools_bin import ecc_py as ecc
    record['native_binary_sha256'] = sha(Path(ecc.__file__))
    def call(name, *args, **kwargs):
        item = {'name': name, 'started_epoch': time.time()}
        record['calls'].append(item); save()
        result = getattr(ecc, name)(*args, **kwargs)
        item.update(result=result, ended_epoch=time.time()); save()
        if result is False:
            raise RuntimeError(name+' failed')
    try:
        call('db_init', config_path=str(conf), output_path=str(out), feature_path=str(out))
        call('tech_lef_init', db['INPUT']['tech_lef_path'])
        call('lef_init', lef_paths=db['INPUT']['lef_paths'])
        call('def_init', def_path=str(layout))
        call('lib_init', lib_paths=libs)
        call('sdc_init', str(script_path)); call('spef_init', str(spef))
        opts = {'-temp_directory_path': str(out/'native')}
        if a.engine == 'sta':
            opts.update({'-output_timing_features': '1', '-output_timing_reports': '1'})
            call('init_sta', config='', config_dict=opts, min_lib_paths=[])
        else:
            call('init_pw', config_dict=opts)
        expected = set(target_list.read_text().splitlines())
        actual = exported_slew_targets(exported.read_text())
        if not expected or actual != expected:
            raise ValueError('effective native slew target set differs from original query')
        record['exact_target_parity'] = {'pins': len(expected), 'matched': True,
                                       'expected_sha256': sha(target_list), 'exported_sha256': sha(exported)}
        save()
        if a.engine == 'sta':
            call('run_sta'); call('destroy_sta')
        else:
            call('run_pw'); call('destroy_pw')
        if any(sha(Path(v)) != h for v, h in fingerprints.items()):
            raise ValueError('input changed during diagnostic')
        record['status'] = 'COMPONENT_COMPLETED_WITH_EXACT_TARGET_PARITY'
    except Exception as exc:
        record.update(status='FAILED_NOT_ACCEPTED', error=repr(exc)); save()
        raise
    save()
    print(record['status'])


if __name__ == '__main__':
    main()
