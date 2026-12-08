#!/usr/bin/env python3
"""Probe ECC Sizer's DRV-only repair using a routed design and extracted SPEF.

This explicitly invokes the native preplace repair component outside the normal
ECC stage order. That mode uses ideal clocks and zero fallback wire RC; it is
not a postroute timing/signoff flow. Outputs are isolated proposals requiring
legalization, routing, equivalence, extraction and full physical/timing checks.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tomllib

from escape_spef_scalars import escape_scalars


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    p.add_argument('--workspace', required=True)
    p.add_argument('--corner', default='MAX')
    p.add_argument('--rc', default='Cworst')
    p.add_argument('--sizer-root', type=Path, required=True)
    p.add_argument('--cpus', required=True)
    p.add_argument('--escape-spef-scalar', action='append', default=[])
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    project, sizer = args.project.resolve(), args.sizer_root.resolve()
    ws = project/args.workspace
    manifest = project/'inputs.json'
    inputs = json.loads(manifest.read_text())
    sta_path, db_path = ws/'config/sta_ecc.json', ws/'config/db_ecc.json'
    sta, db = json.loads(sta_path.read_text()), json.loads(db_path.read_text())
    corners = [v for v in sta['liberty'] if v['corner'] == args.corner]
    if len(corners) != 1:
        raise ValueError('ambiguous or missing PVT corner')
    corner = corners[0]
    libs = [Path(v) for v in corner['path']]
    lefs = [Path(v) for v in [db['INPUT']['tech_lef_path'], *db['INPUT']['lef_paths']]]
    for f in libs+lefs:
        if sha(f) != inputs['view_sha256'][str(f)]:
            raise ValueError('view changed: '+str(f))
    design = tomllib.loads((project/'ecc.toml').read_text())['design']
    name, top = design['name'], design['top']
    layout = ws/'13_filler_ecc/output'/f'{name}_filler.def.gz'
    netlist = layout.with_name(name+'_filler.v.gz')
    temp = str(corner['temperature']).replace('-', 'm')
    spef = ws/'18_rcx_ecc/output'/f'{top}_{args.rc}_{temp}C.spef'
    sdcs = list((ws/'origin/post_CTS').glob('*.ecc.tcl'))
    if len(sdcs) != 1:
        raise ValueError('expected one frozen full SDC')
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    adapter = None
    read_spef = spef
    if args.escape_spef_scalar:
        read_spef = out/spef.name
        adapter = escape_scalars(spef, netlist, args.escape_spef_scalar, read_spef)
    # Native Sizer's command parser tokenizes whitespace, so reject rather than
    # silently misparse paths. No shell interpolation is used.
    files = [manifest, sta_path, db_path, layout, netlist, spef, *sdcs, *libs, *lefs,
             sizer/'bin/Sizer', sizer/'libexec/Sizer', sizer/'src/sizer_os.tcl']
    if any(re.search(r'\s', str(f)) for f in [*files, out]):
        raise ValueError('Sizer probe requires paths without whitespace')
    env = out/'probe.env'
    env.write_text('\n'.join(['-num_vt 3', '-suffix_hvt _9THVT', '-suffix_nvt _9TSVT', '-suffix_lvt _9TLVT',
                             *['-lef '+str(f) for f in lefs], *['-lib '+str(f) for f in libs],
                             '-tclFile '+str(sizer/'src/sizer_os.tcl')])+'\n')
    cmd = out/'probe.cmd'
    options = [('-useOpenSTA', ''), ('-preplace', ''), ('-top', top), ('-def', layout),
               ('-v', netlist), ('-sdc', sdcs[0]), ('-spef', read_spef), ('-outputPath', out),
               ('-def_out_path', out/'candidate.def'), ('-verilog_out_path', out/'candidate.v')]
    cmd.write_text('\n'.join(k+' '+str(v) for k, v in options)+'\n')
    argv = ['taskset', '-c', args.cpus, str(sizer/'bin/Sizer'), '-env', str(env), '-f', str(cmd)]
    record = {'scope': __doc__.strip(), 'source_sha': inputs['source_sha'],
              'script_sha256': sha(Path(__file__)), 'corner': args.corner, 'rc': args.rc,
              'inputs': {str(f): sha(f) for f in [*files, env, cmd]}, 'spef_adapter': adapter,
              'argv': argv, 'acceptance': 'RUNNING_PROPOSAL_NOT_SIGNOFF'}
    result = out/'record.json'
    result.write_text(json.dumps(record, indent=2)+'\n')
    log = out/'run.log'
    with log.open('w') as f:
        run = subprocess.run(argv, cwd=out, stdout=f, stderr=subprocess.STDOUT)
    text = log.read_text(errors='replace')
    errors = [line for line in text.splitlines() if re.search(r'^Error:|\[ERROR\b|terminate called|\*\*\* .*detected', line)]
    outputs = [out/'candidate.def', out/'candidate.v']
    produced = all(f.is_file() and f.stat().st_size for f in outputs)
    unchanged = all(sha(Path(f)) == digest for f, digest in record['inputs'].items())
    record.update(exit_code=run.returncode, errors=errors, log_sha256=sha(log), original_inputs_unchanged=unchanged,
                  outputs={str(f): sha(f) for f in outputs if f.is_file()},
                  acceptance='CANDIDATE_REQUIRES_FULL_REIMPLEMENTATION' if not run.returncode and not errors and produced and unchanged
                  else 'PROBE_FAILED_NOT_ACCEPTED')
    result.write_text(json.dumps(record, indent=2)+'\n')
    print(record['acceptance'])
    if record['acceptance'] == 'PROBE_FAILED_NOT_ACCEPTED':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
