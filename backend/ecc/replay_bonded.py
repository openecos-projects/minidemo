#!/usr/bin/env python3
"""Replay a source-pinned bonded-chip experiment with tracked parameter inputs.

The recipe is an evaluated trial configuration, not a signoff recommendation.
Tool/PDK paths are explicit; generated views and artifacts remain under build/.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
RECIPE = ROOT/'backend/ecc/recipes/bonded_100/recipe.json'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('branch', choices=['base','i2c','plic','gpio','timer','pwm','wdg'])
    p.add_argument('--case', required=True)
    p.add_argument('--source', type=Path, required=True, help='Clean checkout at recipe source_sha')
    p.add_argument('--pdk', type=Path, required=True)
    p.add_argument('--ecc', type=Path, required=True)
    p.add_argument('--tool-python', type=Path, required=True)
    p.add_argument('--tool-internal', type=Path, required=True)
    p.add_argument('--cpus', required=True)
    p.add_argument('--prepare-only', action='store_true')
    a = p.parse_args()
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', a.case):
        p.error('case must be a simple directory name')
    source, pdk, internal = (x.resolve() for x in [a.source,a.pdk,a.tool_internal])
    recipe = json.loads(RECIPE.read_text()); branch = recipe['branches'][a.branch]
    physical = recipe['implementation_parameters']
    for value in [*recipe['common'].values(), branch['placements']]:
        if sha(RECIPE.parent/value['path']) != value['sha256']:
            raise ValueError('tracked recipe asset changed')
    def git(path, *args):
        return subprocess.check_output(['git','-C',str(path),*args],text=True).strip()
    if git(source,'rev-parse','HEAD') != branch['source_sha']:
        raise ValueError('source SHA differs from recipe; use a clean worktree at '+branch['source_sha'])
    if git(source,'status','--porcelain','--untracked-files=no'):
        raise ValueError('source has tracked modifications')
    if git(pdk,'rev-parse','HEAD') != recipe['pdk_sha'] or git(pdk,'diff','--name-only','HEAD'):
        raise ValueError('PDK is not the pinned clean main checkout')
    lock = json.loads((ROOT/'backend/ecc/toolchain.lock.json').read_text())
    binary_sha, = [v for k,v in lock['executable_sha256'].items() if k.endswith('/ecc/ecc')]
    if sha(internal.parent/'ecc') != binary_sha:
        raise ValueError('ECC binary differs from campaign lock')
    project = ROOT/'build/ecc/projects'/a.branch/a.case
    out = ROOT/'build/ecc/replay'/a.branch/a.case
    if project.exists() or out.exists():
        raise FileExistsError('case already exists; use a new case name')
    out.mkdir(parents=True)
    record = {'scope':recipe['scope'], 'recipe_sha256':sha(RECIPE), 'driver_sha256':sha(Path(__file__)),
              'source_sha':branch['source_sha'], 'pdk_sha':recipe['pdk_sha'],
              'ecc_binary_sha256':binary_sha, 'commands':[], 'status':'PREPARING_NOT_ACCEPTED'}
    def save():
        (out/'record.json').write_text(json.dumps(record,indent=2)+'\n')
    def run(label, command):
        with (out/(label+'.log')).open('w') as log:
            result = subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
        record['commands'].append({'label':label,'argv':command,'exit_code':result.returncode,
                                    'log_sha256':sha(out/(label+'.log'))});save()
        if result.returncode:
            raise RuntimeError(label+' failed; see preserved log')
    save()
    try:
        macro = recipe['macro']; directory = source/'lib/sram'/macro
        derived = out/(macro+'.lef')
        run('macro_view',[str(a.tool_python.resolve()),str(ROOT/'backend/ecc/diagnostics/restrict_pg_access.py'),
            str(directory/(macro+'.lef')),'--gds',str(directory/(macro+'.gds')),
            '--layermap',str(pdk/'techfile/icsprout55.layermap'),'--klayout-root',str(internal),
            '--block-removed-metal','--output',str(derived)])
        if sha(derived) != recipe['derived_macro_lef_sha256']:
            raise ValueError('regenerated macro view differs from evaluated view')
        run('prepare',[sys.executable,str(ROOT/'backend/ecc/prepare.py'),a.branch,'--case',a.case,
            '--source',str(source),'--pdk',str(pdk),'--boundary','chip','--frozen-sdc',
            '--frequency',str(physical['frequency_mhz']),'--utilization',str(physical['utilization']),
            '--density',str(physical['density']),'--padding',str(physical['padding']),
            '--sizer-conservative-slew','--m2-rail-legalization','--pg-access-lef',str(derived),
            '--macro-placements',str(RECIPE.parent/branch['placements']['path']),
            '--io-core-pdn',str(RECIPE.parent/recipe['common']['pdn']['path']),
            '--dont-use-list',str(RECIPE.parent/recipe['common']['dont_use']['path'])])
        record['prepared_inputs_sha256'] = sha(project/'inputs.json')
        if a.prepare_only:
            record['status']='PREPARED_NOT_EXECUTED';save();print(project);return
        run('implementation',[sys.executable,'-u',str(ROOT/'backend/ecc/run_bonded_case.py'),str(project),
            '--cpus',a.cpus,'--ecc',str(a.ecc.resolve()),'--tool-python',str(a.tool_python.resolve()),
            '--tool-internal',str(internal)])
        record['status']='EXECUTED_REQUIRES_GATE_AND_COVERAGE_REVIEW';save();print(out)
    except Exception as error:
        record.update(status='FAILED_NOT_ACCEPTED',error=repr(error));save();raise


if __name__ == '__main__':
    main()
