#!/usr/bin/env python3
"""Verify ECC LVS rejects a changed reference pin connection in an isolated fork."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[3]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('project', type=Path)
    p.add_argument('--source-workspace', required=True)
    p.add_argument('--workspace', default='lvs-reference-negative-control')
    p.add_argument('--cpus', default='160-175')
    p.add_argument('--ecc', type=Path, default=ROOT/'.local/ecc_campaign/bin/ecc')
    args = p.parse_args(); project = args.project.resolve(); ecc = args.ecc.resolve()
    source = project/args.source_workspace
    netlist = source/'13_filler_ecc/output/sram_clock_probe_filler.v.gz'
    layout = source/'13_filler_ecc/output/sram_clock_probe_filler.def.gz'
    before = {'netlist':sha(netlist), 'def':sha(layout)}
    baseline = json.loads((source/'14_lvs_ecc/checklist.json').read_text())
    clean = next(v for v in baseline['checklist'] if v['id']=='quality.lvs.clean')
    if clean['state'] != 'pass':
        raise ValueError('positive LVS baseline must pass first')
    out = project/'experiments'/args.workspace; out.mkdir(parents=True,exist_ok=False)
    record = {'scope':'intentional error injection; not a candidate design', 'script_sha256':sha(Path(__file__)),
              'baseline':before,'baseline_checklist_sha256':sha(source/'14_lvs_ecc/checklist.json'),'commands':[]}
    def run(command,label):
        with (out/(label+'.log')).open('w') as f:
            result=subprocess.run(command,stdout=f,stderr=subprocess.STDOUT)
        record['commands'].append({'argv':command,'exit_code':result.returncode,'log_sha256':sha(out/(label+'.log'))})
        return result.returncode
    if run([str(ecc),'workspace','fork',args.source_workspace,args.workspace,'--from','lvs','--project',str(project),'--plain'],'fork'):
        raise RuntimeError('workspace fork failed')
    target=project/args.workspace/'13_filler_ecc/output/sram_clock_probe_filler.v.gz'
    text=gzip.open(target,'rt').read()
    pattern=r'(DFF\S+ address_q_0__reg_p \(.*?\.D\()net28(\),)'
    text,count=re.subn(pattern,r'\g<1>net27\2',text)
    if count!=1:raise ValueError('negative control target changed')
    # Atomic replacement also protects the baseline if the fork used hard links.
    temporary=target.with_suffix('.negative.tmp')
    temporary.write_bytes(gzip.compress(text.encode(),mtime=0));temporary.replace(target)
    record['mutation']={'instance':'address_q_0__reg_p','pin':'D','old_net':'net28','new_net':'net27',
                        'mutated_netlist_sha256':sha(target)}
    if {'netlist':sha(netlist),'def':sha(layout)}!=before:
        raise ValueError('baseline changed')
    run(['taskset','-c',args.cpus,str(ecc),'run','--project',str(project),'--workspace',args.workspace,'--only','lvs','--plain'],'lvs')
    checklist=project/args.workspace/'14_lvs_ecc/checklist.json'
    data=json.loads(checklist.read_text())
    gate=next(v for v in data['checklist'] if v['id']=='quality.lvs.clean')
    record.update(gate=gate,checklist_sha256=sha(checklist),
                  baseline_preserved={'netlist':sha(netlist),'def':sha(layout)}==before)
    (out/'result.json').write_text(json.dumps(record,indent=2)+'\n')
    if gate['state']!='failed' or not record['baseline_preserved']:
        raise RuntimeError('LVS failed to reject the independent reference mismatch')
    print('Negative control rejected:',gate['summary'])


if __name__=='__main__':
    main()
