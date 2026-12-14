#!/usr/bin/env python3
"""Repair independently reported nets in an isolated 9T run."""
import argparse,json,os,re,shutil
from pathlib import Path
from common import ROOT,dump,manifest,run,sha,tool,verify

def main():
    p=argparse.ArgumentParser();p.add_argument('--parent',required=True);p.add_argument('--run',required=True)
    p.add_argument('--iterations',type=int,default=20);a=p.parse_args()
    assert all(re.fullmatch(r'[A-Za-z0-9_-]+',s) for s in [a.parent,a.run])
    assert 1<=a.iterations<=64 and a.parent!=a.run
    parent=ROOT/'build/pdk_ics55_main'/a.parent;base=parent.parent/a.run
    stage=parent/'physical';prior=json.loads((stage/'results.json').read_text())
    assert prior['completed'];verify(json.loads((stage/'inputs.json').read_text()))
    for name,digest in prior['artifacts'].items():assert sha(stage/name)==digest,name
    drc=parent/'post_route/drc.rpt';assert 'violation type:' in drc.read_text()
    base.mkdir();out=base/'physical';out.mkdir()
    # Shared logical evidence is immutable. The physical implementation and all
    # checks after repair are new outputs under this run.
    for name in ['synthesis','chip','sta','verification']:(base/name).symlink_to(parent/name,target_is_directory=True)
    copied=[stage/'input.v',stage/'pre_detail.odb',*sorted(stage.glob('route_estimate*.spef'))]
    for path in copied:shutil.copy2(path,out/path.name)
    flow=ROOT/'backend/physical/repair_detail.tcl'
    files=[Path(__file__),flow,ROOT/'backend/ics55_main/common.py',Path(tool('openroad')),
           stage/'routed.odb',stage/'routed.v',stage/'config.tcl',stage/'inputs.json',stage/'results.json',drc,*copied]
    inputs=manifest(out,files)
    config=out/'config.tcl';config.write_text(f'source {{{stage}/config.tcl}}\nset PARENT {{{stage}}}\nset OUT {{{out}}}\nset ITERATIONS {a.iterations}\nset DRC_REPORT {{{drc}}}\n')
    shutil.copy2(flow,out/'executed_flow.tcl')
    text=run([tool('openroad'),'-threads','8','-exit',flow],out/'flow.log',env=dict(os.environ,DETAIL_CONFIG=str(config)))
    assert 'DETAIL_COMPLETE' in text
    verify(inputs);verify(json.loads((stage/'inputs.json').read_text()))
    for name,digest in prior['artifacts'].items():assert sha(stage/name)==digest,name
    count=(out/'drc.rpt').read_text().count('violation type:')
    dump(out/'results.json',{'status':'ROUTED_REQUIRES_INDEPENDENT_CHECK','completed':True,
        'router_drc_count':count,'parent_run':a.parent,'pdk_inputs_sha256':sha(out/'inputs.json'),
        'artifacts':{p.name:sha(p) for p in out.iterdir() if p.is_file() and p.name not in ['results.json','inputs.json']},
        'scope':'Signal geometry repair with unchanged cells and logical nets. Parent global-route RC estimate retained; no extraction or signoff.'})
    print('DETAIL_REPAIR_ROUTED',count,flush=True)
if __name__=='__main__':main()
