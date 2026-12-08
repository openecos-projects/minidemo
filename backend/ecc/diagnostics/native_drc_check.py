#!/usr/bin/env python3
"""Reload a routed DEF with ECC's native DRC and original SRAM LEF.

This supplemental control does not replace the recorded ECC workflow/signoff.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys
import tomllib


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('project',type=Path);p.add_argument('--workspace',required=True)
    p.add_argument('--original-macro-lef',type=Path,required=True)
    p.add_argument('--macro-view-role', choices=['original', 'derived_diagnostic'], default='original',
                   help='Explicitly label a derived-view differential check; it cannot count as original-view acceptance')
    p.add_argument('--tool-internal',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--def-file',type=Path,help='Explicit isolated layout candidate; original workflow is unchanged')
    args=p.parse_args(); project=args.project.resolve(); workspace=project/args.workspace
    inputs=json.loads((project/'inputs.json').read_text())
    original=args.original_macro_lef.resolve()
    if sha(original) not in inputs['view_sha256'].values():raise ValueError('original macro was not a frozen input')
    adapter = inputs.get('pg_access_adapter')
    if adapter:
        key = 'original_lef_sha256' if args.macro_view_role == 'original' else 'derived_lef_sha256'
        if sha(original) != adapter[key]:
            raise ValueError('macro LEF hash does not match declared view role: ' + args.macro_view_role)
    source_config=workspace/'config/db_ecc.json'; config=json.loads(source_config.read_text())
    lefs=config['INPUT']['lef_paths']
    matches=[v for v in lefs if v.endswith('_ports.lef')]
    if len(matches)!=1:raise ValueError('expected one macro LEF')
    lefs=[str(original) if v==matches[0] else v for v in lefs]
    design_name=tomllib.loads((project/'ecc.toml').read_text())['design']['name']
    design=args.def_file.resolve() if args.def_file else workspace/'13_filler_ecc/output'/f'{design_name}_filler.def.gz'
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
    tech=Path(config['INPUT']['tech_lef_path'])
    for view in [tech]+[Path(v) for v in lefs]:
        if sha(view) not in inputs['view_sha256'].values():raise ValueError('unfrozen view: '+str(view))
    config['INPUT'].update(lef_paths=lefs,def_path=str(design))
    config['OUTPUT']['output_dir_path']=str(out)
    conf=out/'db.json';conf.write_text(json.dumps(config,indent=2)+'\n')
    os.environ.setdefault('ECC_LOGGER_THROW_ON_ERROR','1')
    sys.path.insert(0,str(args.tool_internal.resolve()))
    from ecc_tools_bin import ecc_py as ecc
    record={'scope':('ECC native DRC reload with original macro LEF; not complete tapeout signoff'
                     if args.macro_view_role == 'original' else
                     'ECC native DRC differential reload with derived macro LEF; not original-view or tapeout acceptance'),
            'macro_view_role':args.macro_view_role,
            'script_sha256':sha(Path(__file__)),'native_binary_sha256':sha(Path(ecc.__file__)),
            'source_config_sha256':sha(source_config),'check_config_sha256':sha(conf),
            'input_def_sha256':sha(design),'macro_lef_sha256':sha(original),
            'original_macro_lef_sha256':sha(original) if args.macro_view_role == 'original' else None,
            'views':{str(v):sha(Path(v)) for v in [str(tech)]+lefs},'calls':[]}
    def call(name,*pos,**kw):
        result=getattr(ecc,name)(*pos,**kw);record['calls'].append({'name':name,'positional':list(pos),'args':kw,'result':result})
        if result is False:raise RuntimeError(name+' failed')
    call('db_init',config_path=str(conf),output_path=str(out),feature_path=str(out))
    call('tech_lef_init',str(tech))
    call('lef_init',lef_paths=lefs)
    call('def_init',def_path=str(design))
    call('init_drc',temp_directory_path=str(out/'drc'),thread_number=16)
    call('run_drc');call('destroy_drc')
    violations=out/'drc/violation_map.json'
    data=json.loads(violations.read_text())
    if not isinstance(data,list):raise ValueError('invalid DRC output')
    record.update(violation_count=len(data),distribution=dict(Counter(x['type'] for x in data)),
                  violations_sha256=sha(violations))
    (out/'result.json').write_text(json.dumps(record,indent=2)+'\n')
    print(args.macro_view_role+' native DRC:',record['violation_count'],record['distribution'])


if __name__=='__main__':
    main()
