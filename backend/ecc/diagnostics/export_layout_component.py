#!/usr/bin/env python3
"""Export an isolated ECC layout component without changing workflow/signoff state.

This exercises the installed native GDS writer and installed PDK merge function.
The minimal shadow project is solely an input to the delivery geometry auditors;
its directory names do not certify that a workflow harden gate has passed.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tomllib
import traceback


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    p.add_argument('--workspace', required=True)
    p.add_argument('--tool-internal', required=True, type=Path)
    p.add_argument('--archive-reader', required=True, type=Path,
                   help='Isolated PyInstaller reader for the installed executable modules')
    p.add_argument('--output', required=True, type=Path)
    a = p.parse_args()
    project = a.project.resolve()
    ws = project / a.workspace
    manifest = json.loads((project / 'inputs.json').read_text())
    design = tomllib.loads((project / 'ecc.toml').read_text())['design']
    source_def = ws / '13_filler_ecc/output' / (design['name'] + '_filler.def.gz')
    source_config = ws / 'config/db_ecc.json'
    config = json.loads(source_config.read_text())
    views = manifest['view_sha256']
    libraries = [Path(v) for v in views if v.endswith('.gds')]
    maps = [Path(v) for v in views if v.endswith('/icsprout55.layermap')]
    assert libraries and len(maps) == 1, 'missing/ambiguous frozen GDS libraries or layer map'
    physical_views = [Path(config['INPUT']['tech_lef_path'])]
    physical_views += [Path(v) for v in config['INPUT']['lef_paths']]
    physical_views += libraries + maps
    for view in physical_views:
        assert sha(view) == views[str(view)], 'changed physical view: ' + str(view)
    out = a.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    shadow = out / 'project'
    component = shadow / 'component'
    (component / 'config').mkdir(parents=True)
    (component / '13_filler_ecc/output').mkdir(parents=True)
    (component / '22_harden_ecc/output').mkdir(parents=True)
    for name in ['ecc.toml', 'inputs.json']:
        shutil.copy2(project / name, shadow / name)
    copied_def = component / '13_filler_ecc/output' / source_def.name
    shutil.copy2(source_def, copied_def)
    assert sha(copied_def) == sha(source_def)
    config['INPUT']['def_path'] = str(copied_def)
    config['OUTPUT']['output_dir_path'] = str(out / 'native')
    conf = component / 'config/db_ecc.json'
    conf.write_text(json.dumps(config, indent=2) + '\n')
    shutil.copy2(source_config, out / 'source_db.json')
    gds = component / '22_harden_ecc/output' / (design['name'] + '_harden.gds')
    os.environ.setdefault('ECC_LOGGER_THROW_ON_ERROR', '1')
    from frozen_modules import install
    executable = install(a.tool_internal, a.archive_reader)
    sys.path.insert(0, str(a.tool_internal.resolve()))
    from ecc_tools_bin import ecc_py as ecc
    from chipcompiler.tools.ecc import gds_merge
    record = {
        'scope': __doc__.strip(), 'status': 'RUNNING_COMPONENT_EXPORT_NOT_SIGNOFF',
        'script_sha256': sha(__file__), 'source_sha': manifest['source_sha'],
        'native_binary_sha256': sha(ecc.__file__),
        'ecc_executable_sha256': sha(executable),
        'module_adapter_sha256': sha(Path(__file__).with_name('frozen_modules.py')),
        'installed_merge_sha256': sha(gds_merge.__file__),
        'inputs': {str(v): sha(v) for v in [project / 'inputs.json', project / 'ecc.toml',
                                           out / 'source_db.json', source_def, *physical_views]},
        'shadow_config_sha256': sha(conf), 'calls': [],
    }

    def save():
        (out / 'record.json').write_text(json.dumps(record, indent=2) + '\n')

    def call(name, *args, **kwargs):
        result = getattr(ecc, name)(*args, **kwargs)
        record['calls'].append({'name': name, 'args': args, 'kwargs': kwargs, 'result': result})
        save()
        if result is False:
            raise RuntimeError(name + ' failed')

    save()
    try:
        call('db_init', config_path=str(conf), output_path=str(out / 'native'), feature_path=str(out / 'native'))
        call('tech_lef_init', config['INPUT']['tech_lef_path'])
        call('lef_init', lef_paths=config['INPUT']['lef_paths'])
        call('def_init', def_path=str(copied_def))
        call('gds_save', gds_name=str(gds), layer_map_path=str(maps[0]))
        shutil.copy2(gds, out / 'abstract.gds')
        record['abstract_gds_sha256'] = sha(out / 'abstract.gds')
        result = gds_merge.merge_pdk_gds(gds, libraries)
        record['merge'] = {'merged': result.merged, 'missing': result.missing}
        assert not result.missing, 'native merge left abstract masters'
        record['merged_gds_sha256'] = sha(gds)
        assert sha(source_def) == record['inputs'][str(source_def)], 'live source changed during export'
        record['status'] = 'EXPORTED_COMPONENT_REQUIRES_GEOMETRY_AUDIT_NOT_SIGNOFF'
    except BaseException:
        record['status'] = 'FAILED_COMPONENT_EXPORT'
        record['error'] = traceback.format_exc()
        raise
    finally:
        save()


if __name__ == '__main__':
    main()
