#!/usr/bin/env python3
"""Route a preserved pre-detail database with explicit process routing limits."""
import argparse,json,os,re,shutil
from pathlib import Path
import checkpoint
from physical import checkpoint_digest
from common import ROOT,dump,manifest,run,sha,tool,verify

def main():
    p=argparse.ArgumentParser();p.add_argument('--parent',required=True);p.add_argument('--run',required=True);a=p.parse_args()
    assert a.parent!=a.run and all(re.fullmatch(r'[A-Za-z0-9_-]+',s) for s in [a.parent,a.run])
    parent=ROOT/'build/pdk_ics55_main'/a.parent;stage=parent/'physical'
    result=json.loads((stage/'results.json').read_text())
    assert result.get('checkpoint_sha256'),'Parent has no pre-detail digest'
    assert result['log_sha256']==sha(stage/'flow.log'),'Changed parent log'
    log=(stage/'flow.log').read_text()
    assert 'GLOBAL_COMPLETE' in log and checkpoint_digest(log)==result['checkpoint_sha256']
    hashes=checkpoint.check(stage,result['checkpoint_sha256'])
    prior=json.loads((stage/'inputs.json').read_text())
    # A routing-driver change is intentional. Its exact parent version is
    # preserved in executed_flow.tcl; every other physical input must match.
    original=ROOT/'backend/ics55_main/physical.tcl'
    assert prior['inputs'][str(Path(tool('openroad')).resolve())]==sha(tool('openroad'))
    bound=[]
    for name,digest in prior['inputs'].items():
        path=stage/'executed_flow.tcl' if Path(name)==original else Path(name)
        assert sha(path)==digest,f'Changed checkpoint input: {name}'
        bound.append(path)
    assert 'VIOLATED' not in (stage/'global_final_rules.rpt').read_text()
    base=parent.parent/a.run;base.mkdir();out=base/'physical';out.mkdir()
    for name in ['synthesis','chip','sta']:(base/name).symlink_to(parent/name,target_is_directory=True)
    copied=[]
    for name in checkpoint.COPIED:
        shutil.copy2(stage/name,out/name)
        assert sha(out/name)==hashes[name],name
        copied.append(out/name)
    flow=ROOT/'backend/ics55_main/route_checkpoint.tcl'
    files=[*bound,*copied,Path(__file__),flow,original,ROOT/'backend/ics55_main/common.py',Path(tool('openroad')),
           *(stage/name for name in checkpoint.FILES),stage/checkpoint.STAMP,stage/'results.json',stage/'flow.log']
    config=out/'config.tcl';config.write_text(f'source {{{stage}/config.tcl}}\nset OUT {{{out}}}\nset CHECKPOINT {{{out}/pre_detail.odb}}\n')
    shutil.copy2(flow,out/'executed_flow.tcl')
    inputs=manifest(out,[*files,config,out/'executed_flow.tcl'])
    checkpoint.check(stage,result['checkpoint_sha256'])
    log=run([tool('openroad'),'-threads','8','-exit',out/'executed_flow.tcl'],out/'flow.log',timeout=3600,
            env=dict(os.environ,DETAIL_CONFIG=str(config)))
    assert 'DETAIL_COMPLETE' in log
    verify(inputs)
    dump(out/'results.json',{'status':'ROUTED_REQUIRES_INDEPENDENT_CHECK','completed':True,'parent_run':a.parent,
        'router_drc_count':(out/'drc.rpt').read_text().count('violation type:'),'pdk_inputs_sha256':sha(out/'inputs.json'),
        'artifacts':{p.name:sha(p) for p in out.iterdir() if p.is_file() and p.name!='results.json'},
        'scope':'Bound pre-detail checkpoint; explicit MET1-T4M2 routing. Requires independent DRC, STA, equivalence and functional checks; no extraction or signoff.'})
    print('CHECKPOINT_ROUTED',flush=True)

if __name__=='__main__':main()
