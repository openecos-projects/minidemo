#!/usr/bin/env python3
"""Insert audited physical PAD overlays before routing in an isolated ECC fork.

This is a recorded input adapter using ECC native APIs, not foundry approval of
the bonding plan. Every downstream implementation/check must be rerun.
"""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[3]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project', type=Path)
    parser.add_argument('--source-workspace', required=True)
    parser.add_argument('--workspace', default='bonded-pad-experiment')
    parser.add_argument('--proposal', type=Path, required=True)
    parser.add_argument('--tool-internal', type=Path, required=True)
    parser.add_argument('--model-physical-pads', action='store_true',
                        help='Declare strictly zero-pin PAD masters for native LEC/STA input coverage')
    parser.add_argument('--ecc', type=Path, default=ROOT/'.local/ecc_campaign/bin/ecc')
    args = parser.parse_args()
    project = args.project.resolve()
    source = project/args.source_workspace
    inputs = json.loads((project/'inputs.json').read_text())
    name = tomllib.loads((project/'ecc.toml').read_text())['design']['name']
    relative = Path('04_post_floorplan_ecc/output')/(name+'_post_floorplan.def.gz')
    original = source/relative
    baseline = sha(original)
    proposal = json.loads(args.proposal.read_text())
    if proposal['input_def_sha256'] != baseline:
        raise ValueError('bonding proposal is for a different floorplan')
    for key in ['missing_landings','pad_metal_overlaps','pad_to_io_contacts_outside_intended_pins']:
        if proposal[key]:
            raise ValueError('geometric bonding audit failed: '+key)
    out = project/'experiments'/args.workspace
    out.mkdir(parents=True, exist_ok=False)
    record = {'scope':'pre-route physical PAD input adapter; bonding rules not established',
              'script_sha256':sha(Path(__file__)), 'proposal_sha256':sha(args.proposal),
              'source_workspace':args.source_workspace, 'baseline_def_sha256':baseline}
    command = [str(args.ecc.resolve()),'workspace','fork',args.source_workspace,args.workspace,
               '--from','preplace','--project',str(project),'--plain']
    with (out/'fork.log').open('w') as log:
        result = subprocess.run(command,stdout=log,stderr=subprocess.STDOUT)
    record['fork'] = {'argv':command,'returncode':result.returncode,'log_sha256':sha(out/'fork.log')}
    if result.returncode:
        raise RuntimeError('native workspace fork failed')
    target = project/args.workspace
    config_path = target/'config/db_ecc.json'
    config = json.loads(config_path.read_text())
    for path in [config['INPUT']['tech_lef_path'],*config['INPUT']['lef_paths']]:
        if sha(Path(path)) != inputs['view_sha256'][path]:
            raise ValueError('physical view changed: '+path)
    config['INPUT']['def_path'] = str(target/relative)
    config['OUTPUT']['output_dir_path'] = str(out)
    adapter_config = out/'db.json'
    adapter_config.write_text(json.dumps(config,indent=2)+'\n')
    record['native_config_sha256'] = sha(adapter_config)
    text = gzip.open(original,'rt').read()
    dbu = int(re.search(r'UNITS DISTANCE MICRONS (\d+)',text)[1])
    sys.path.insert(0,str(args.tool_internal.resolve()))
    os.environ.setdefault('ECC_LOGGER_THROW_ON_ERROR','1')
    from ecc_tools_bin import ecc_py as ecc
    record['native_binary_sha256'] = sha(Path(ecc.__file__))
    record['calls'] = []

    def call(method,*pos,**kw):
        result = getattr(ecc,method)(*pos,**kw)
        record['calls'].append({'method':method,'positional':list(pos),'args':kw,'result':result})
        if result is False:
            raise RuntimeError(method+' failed')

    call('db_init',config_path=str(adapter_config),output_path=str(out),feature_path=str(out))
    call('tech_lef_init',config['INPUT']['tech_lef_path'])
    call('lef_init',lef_paths=config['INPUT']['lef_paths'])
    call('def_init',def_path=str(target/relative))
    for i,item in enumerate(proposal['placements']):
        x,y,orientation = item['placement']
        # place_instance enforces disjoint PAD bounding boxes, unsuitable for
        # the released IO + bonding PAD overlays. Create the already-audited
        # physical instances directly; downstream DRC/LVS remain enabled.
        call('create_inst',inst_name=f'BOND_PAD_{i}',coord_x=round(float(x)*dbu),
             coord_y=round(float(y)*dbu),orient=orientation,cell_master=item['bond_master'],
             type='DIST',status='FIXED')
    derived = out/'bonded.def.gz'
    call('def_save',def_name=str(derived))
    new_text = gzip.open(derived,'rt').read()
    if len(re.findall(r'^\s*-\s+BOND_PAD_\d+\s',new_text,re.M)) != proposal['count']:
        raise ValueError('PAD instance count mismatch')
    # The PAD LEFs have no electrical pins. Do not change the independent
    # functional reference netlist; native checks must handle physical cells.
    replacement = (target/relative).with_suffix('.bonded.tmp')
    replacement.write_bytes(derived.read_bytes())
    replacement.replace(target/relative)
    if sha(original) != baseline:
        raise ValueError('baseline was modified')
    record.update(inserted_pads=proposal['count'],derived_def_sha256=sha(target/relative),
                  baseline_preserved=True,reference_netlist_changed=False,
                  downstream_checks='NOT_RUN; resume this workspace from preplace')
    if args.model_physical_pads:
        # These are physical geometry declarations, not characterized IO models.
        # Refuse any master with electrical pins; never abstract a real IO cell.
        masters = sorted({item['bond_master'] for item in proposal['placements']})
        declarations = {}
        for lef in config['INPUT']['lef_paths']:
            lef_text = Path(lef).read_text()
            for master in masters:
                blocks = re.findall(r'(?ms)^MACRO\s+' + re.escape(master) +
                                    r'\s*$(.*?)^END\s+' + re.escape(master) + r'\s*$', lef_text)
                for block in blocks:
                    if master in declarations or re.search(r'\b(?:PIN|PG_PIN)\b', block):
                        raise ValueError('PAD model is not uniquely zero-pin: ' + master)
                    if not re.search(r'\bCLASS\s+PAD\s*;', block):
                        raise ValueError('not a physical PAD master: ' + master)
                    size = re.search(r'\bSIZE\s+([\d.]+)\s+BY\s+([\d.]+)\s*;', block)
                    if not size:
                        raise ValueError('PAD dimensions missing: ' + master)
                    declarations[master] = {'lef': lef, 'lef_sha256': sha(Path(lef)),
                                            'area': float(size[1]) * float(size[2]), 'pin_count': 0}
        if set(declarations) != set(masters):
            raise ValueError('some physical PAD masters have no released LEF')
        model = out / 'physical_pads.lib'
        lines = ['/* Geometry-only, zero-port declarations; no electrical/timing characterization. */',
                 'library (minidemo_physical_pads) {', '  delay_model : table_lookup;',
                 '  time_unit : "1ns";', '  voltage_unit : "1V";', '  current_unit : "1mA";',
                 '  capacitive_load_unit (1,pf);']
        for master, info in declarations.items():
            lines += [f'  cell ({master}) {{', f'    area : {info["area"]};',
                      '    dont_use : true;', '    dont_touch : true;', '  }']
        model.write_text('\n'.join(lines + ['}', '']))
        params = target / 'home/params.toml'
        old = params.read_text()
        parsed = tomllib.loads(old)
        previous_libs = parsed['params']['pdk_overrides']['libs']
        section = '[params.pdk_overrides]'
        prefix, body = old.split(section, 1)
        body, count = re.subn(r'(?m)^libs\s*=\s*\[',
                             'libs = [\n    ' + json.dumps(str(model)) + ',', body, count=1)
        if count != 1:
            raise ValueError('no persisted PDK libraries')
        new = prefix + section + body
        new, corner_count = re.subn(r'(?m)^path\s*=\s*\[',
                                  'path = [\n    ' + json.dumps(str(model)) + ',', new)
        verify = tomllib.loads(new)
        if verify['params']['pdk_overrides']['libs'] != [str(model), *previous_libs]:
            raise ValueError('unexpected PDK library adaptation')
        verify['params']['pdk_overrides']['libs'] = previous_libs
        old_corners = parsed['params']['config_overrides']['sta']['liberty']
        new_corners = verify['params']['config_overrides']['sta']['liberty']
        if corner_count != len(old_corners):
            raise ValueError('unexpected timing-library fields')
        for old_corner, new_corner in zip(old_corners, new_corners, strict=True):
            if new_corner['path'] != [str(model), *old_corner['path']]:
                raise ValueError('unexpected timing-library adaptation')
            new_corner['path'] = old_corner['path']
        if verify != parsed:
            raise ValueError('unrelated parameter changed')
        before = sha(params)
        params.write_text(new)
        sta = target / 'config/sta_ecc.json'
        sta_before = sha(sta)
        sta_config = json.loads(sta.read_text())
        for corner in sta_config['liberty']:
            corner['path'].append(str(model))
        sta.write_text(json.dumps(sta_config, indent=2) + '\n')
        # Sizer obtains max libraries from the persisted DB input and min
        # libraries from STA corners. Both must contain physical declarations.
        persisted_db = json.loads(config_path.read_text())
        db_before = sha(config_path)
        persisted_db['INPUT']['lib_path'].insert(0, str(model))
        config_path.write_text(json.dumps(persisted_db, indent=2) + '\n')
        record['physical_models'] = {'scope': 'Zero-pin physical masters only; no functional cells abstracted',
            'masters': declarations, 'path': str(model), 'sha256': sha(model),
            'params_before_sha256': before, 'params_after_sha256': sha(params),
            'sta_before_sha256': sta_before, 'sta_after_sha256': sha(sta),
            'db_before_sha256': db_before, 'db_after_sha256': sha(config_path)}
    (out/'adapter.json').write_text(json.dumps(record,indent=2)+'\n')
    print('Inserted physical bonding pads:',proposal['count'],'into',args.workspace)


if __name__ == '__main__':
    main()
