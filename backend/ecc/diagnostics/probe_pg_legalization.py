#!/usr/bin/env python3
"""Isolated native DreamPlace geometry experiment; never edits a flow workspace.

Run with the ECC distribution's Python. The resulting DEF requires native DRC,
connectivity/fixed-placement review and a complete rerun before acceptance.
"""
import argparse
import gzip
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import sys


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workspace', type=Path, required=True)
    p.add_argument('--tool-internal', type=Path, required=True)
    p.add_argument('--archive-reader', type=Path, required=True,
                   help='Isolated PyInstaller installation used to read the original ECC Python modules')
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--mode', choices=['soft', 'hybrid_hard'], required=True)
    p.add_argument('--skip-if-legal', type=int, choices=[0, 1], required=True)
    p.add_argument('--pa-refine', action='store_true',
                   help='Enable the released M2 pin-access placement refinement after legalization')
    p.add_argument('--rail-margin-dbu', type=int, default=0,
                   help='Diagnostic placement-geometry adapter: expand narrow vertical rail boxes in X only. '
                        'Does not alter physical PG or PDK; not a stock full-flow parameter.')
    args = p.parse_args()
    if not 0 <= args.rail_margin_dbu <= 2000:
        p.error('--rail-margin-dbu must be between 0 and 2000')
    ws, internal, out = (v.resolve() for v in
                         [args.workspace, args.tool_internal, args.output])
    out.mkdir(parents=True, exist_ok=False)
    driver_snapshot = out / 'driver_snapshot.py'
    driver_snapshot.write_bytes(Path(__file__).read_bytes())
    stage = ws / '11_timing_optimization_sizer'
    source_conf = stage / 'config/dreamplace_ecc.json'
    conf = json.loads(source_conf.read_text())
    defs = list((stage / 'output').glob('*_timing_optimization.def.gz'))
    assert len(defs) == 1
    source_def = defs[0]
    source_v = source_def.with_name(source_def.name.replace('.def.gz', '.v.gz'))
    if args.rail_margin_dbu:
        layout = gzip.open(source_def, 'rt').read()
        if not re.search(r'UNITS DISTANCE MICRONS\s+1000\s*;', layout):
            raise ValueError('Rail-margin adapter requires verified 1000 DBU/um')
    conf.update(def_input=str(source_def), verilog_input=str(source_v),
                result_dir=str(out / 'data'), num_threads=16, plot_flag=0,
                global_place_flag=0, legalize_flag=1, detailed_place_flag=0,
                with_sta=0, timing_opt_flag=0, timing_eval_flag=0,
                diff_timing_driven_placement=0, differentiable_timing_obj=0,
                skip_legalize_if_legal_flag=args.skip_if_legal,
                m2_pg_rail_legalization_blockage_flag=1,
                m2_pg_rail_legalization_mode=args.mode)
    if args.pa_refine:
        conf['m2_pa_refine_flag'] = 1
    assert conf['place_io_engine'] == 'ecc'
    assert conf['placement_sizing_mode'] == 'place_only'
    effective = out / 'params.json'
    effective.write_text(json.dumps(conf, indent=2) + '\n')
    db_source = ws / 'config/db_ecc.json'
    db = json.loads(db_source.read_text())
    db['INPUT']['def_path'] = str(source_def)
    db['OUTPUT']['output_dir_path'] = str(out)
    db_path = out / 'db.json'
    db_path.write_text(json.dumps(db, indent=2) + '\n')
    record = {'scope': 'ECC native geometry-only legalization proposal; not signoff',
              'status': 'RUNNING', 'argv': sys.argv,
              'inputs': {str(f): sha(f) for f in
                         [driver_snapshot, source_conf, source_def, source_v, db_source]},
              'parameters_sha256': sha(effective), 'db_sha256': sha(db_path),
              'views': {str(f): sha(f) for f in
                        [db['INPUT']['tech_lef_path']] + db['INPUT']['lef_paths']}}
    if args.rail_margin_dbu:
        record['rail_margin_adapter'] = {
            'scope': 'Change exported placement rail boxes only; physical DB, DEF PG, PDK and DRC rules unchanged',
            'dbu_per_um': 1000, 'x_margin_dbu': args.rail_margin_dbu,
            'selection': 'positive width <= 300 DBU, height >= 1800 DBU, height > 10*width',
            'exports': [],
        }
    def save():
        (out / 'record.json').write_text(json.dumps(record, indent=2) + '\n')
    save()
    os.environ.setdefault('ECC_LOGGER_THROW_ON_ERROR', '1')
    try:
        from frozen_modules import install
        executable = install(internal, args.archive_reader)
        record['ecc_executable_sha256'] = sha(executable)
        record['module_adapter_sha256'] = sha(Path(__file__).with_name('frozen_modules.py'))
        sys.path.insert(0, str(internal))
        logging.basicConfig(level=logging.INFO)
        from ecc_tools_bin import ecc_py as ecc
        from dreamplace.Params import Params
        from dreamplace.Placer import PlacementEngine
        record['native_binary_sha256'] = sha(ecc.__file__)
        record['dreamplace_sources'] = {str(f.relative_to(internal)): sha(f) for f in
            [internal / 'dreamplace/Placer.py', internal / 'dreamplace/NonLinearPlace.py',
             internal / 'dreamplace/ops/placeio_ecc/place_io.py']}
    except Exception as error:
        record.update(status='DRIVER_IMPORT_FAILED', error=repr(error))
        save()
        raise
    # Narrow wrapper equivalent to ECCToolsModule's geometry API; no STA calls.
    class DB:
        dir_workspace = str(out)
        def get_dmInst_ptr(self):
            return ecc.get_dmInst()
        def pydb(self, dm, nx, ny, route, with_sta, **kw):
            assert not with_sta
            pydb = ecc.pydb(dm, nx, ny, route, with_sta,
                kw.get('include_m2_pg_rail_blockage', False),
                kw.get('include_m2_pg_rail_density', True),
                kw.get('timing_model_only', False))
            if args.rail_margin_dbu:
                export = {}
                for field in ['m2_pg_rail_density_boxes', 'm2_pg_rail_boxes']:
                    before = [list(box) for box in getattr(pydb, field)]
                    after = [box.copy() for box in before]
                    changed = []
                    for index, box in enumerate(after):
                        width, height = box[2]-box[0], box[3]-box[1]
                        if 0 < width <= 300 and height >= 1800 and height > 10*width:
                            box[0] -= args.rail_margin_dbu
                            box[2] += args.rail_margin_dbu
                            changed.append(index)
                    setattr(pydb, field, after)
                    if [list(box) for box in getattr(pydb, field)] != after:
                        raise RuntimeError('Native placement input did not retain rail-margin geometry')
                    export[field] = {'before': before, 'after': after, 'changed_indices': changed}
                if not export['m2_pg_rail_density_boxes']['changed_indices']:
                    raise RuntimeError('No vertical density rail boxes selected')
                geometry_path = out / ('rail_geometry_export_%d.json' %
                                       len(record['rail_margin_adapter']['exports']))
                geometry_path.write_text(json.dumps(export, indent=2)+'\n')
                record['rail_margin_adapter']['exports'].append({
                    'path': str(geometry_path), 'sha256': sha(geometry_path),
                    'changed_counts': {field: len(value['changed_indices'])
                                       for field, value in export.items()}})
                save()
            return pydb
        def write_placement_back(self, dm, x, y):
            return ecc.write_placement_back(dm, x, y)
        def def_save(self, path):
            return ecc.def_save(def_name=str(path))
        def verilog_save(self, path, cell_names=None):
            return ecc.netlist_save(netlist_path=str(path), exclude_cell_names=cell_names or set())
    try:
        for result in [ecc.db_init(config_path=str(db_path), output_path=str(out), feature_path=str(out)),
                       ecc.tech_lef_init(db['INPUT']['tech_lef_path']),
                       ecc.lef_init(lef_paths=db['INPUT']['lef_paths']),
                       ecc.def_init(def_path=str(source_def))]:
            if result is False:
                raise RuntimeError('native database initialization failed')
        params = Params()
        params.fromJson(conf)
        for name in conf:
            setattr(params, '_' + name + '_explicit', True)
        engine = PlacementEngine(params)
        engine.setup_rawdb(DB())
        result = engine.run()
        record['ppa'] = result
        status = str(result.get('status') or '').lower()
        if status and status not in {'ok', 'success', 'completed'}:
            raise RuntimeError('native legalization returned ' + status)
        if not status and not math.isfinite(float(result.get('hpwl', float('nan')))):
            raise RuntimeError('no successful native legalization result')
        engine.write_back(str(out / 'candidate.def'))
        engine.write_verilog(str(out / 'candidate.v'))
        record['outputs'] = {str(f): sha(f) for f in [out / 'candidate.def', out / 'candidate.v']}
        assert all(sha(f) == h for f, h in record['inputs'].items())
        record['status'] = 'PROPOSAL_REQUIRES_DRC_AND_COMPLETE_FLOW'
    except Exception as error:
        record.update(status='FAILED', error=repr(error))
        raise
    finally:
        save()


if __name__ == '__main__':
    main()
