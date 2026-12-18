#!/usr/bin/env python3
"""Repair independently reported nets in an isolated 9T run."""
import argparse,json,os,shutil
from pathlib import Path
from run_layout import backend_inputs, output_dir
from common import ROOT,dump,manifest,run,sha,tool,verify

def main():
    p=argparse.ArgumentParser();p.add_argument('--parent',required=True);p.add_argument('--run',required=True)
    p.add_argument('--avoid-marked-access',action='store_true',
                   help='Temporarily block the MET2 access of vias touching MET1 spacing markers')
    p.add_argument('--iterations',type=int,default=20);a=p.parse_args()
    assert 1<=a.iterations<=64 and a.parent!=a.run
    parent=backend_inputs(a.parent);base=output_dir(a.run)
    stage=parent/'physical';prior=json.loads((stage/'results.json').read_text())
    assert prior['completed'];verify(json.loads((stage/'inputs.json').read_text()))
    for name,digest in prior['artifacts'].items():assert sha(stage/name)==digest,name
    drc=parent/'post_route/drc.rpt';assert 'violation type:' in drc.read_text()
    base.mkdir(parents=True);out=base/'physical';out.mkdir()
    # Shared logical evidence is immutable. The physical implementation and all
    # checks after repair are new outputs under this run.
    for name in ['synthesis','chip','sta','verification']:(base/name).symlink_to(parent/name,target_is_directory=True)
    copied=[stage/'input.v',stage/'pre_detail.odb',*sorted(stage.glob('route_estimate*.spef'))]
    for path in copied:shutil.copy2(path,out/path.name)
    flow=ROOT/'backend/physical/repair_detail.tcl'
    files=[Path(__file__),flow,ROOT/'backend/ics55_main/common.py',Path(tool('openroad')),
           stage/'routed.odb',stage/'routed.v',stage/'config.tcl',stage/'inputs.json',stage/'results.json',drc,*copied]
    config=out/'config.tcl'
    commands=f'source {{{stage}/config.tcl}}\nset PARENT {{{stage}}}\nset OUT {{{out}}}\nset ITERATIONS {a.iterations}\nset DRC_REPORT {{{drc}}}\n'
    if a.avoid_marked_access:
        from drc import access
        script=Path(access.__file__).with_suffix('.tcl')
        plan=out/'access.txt'
        points=access.write_plan(drc,stage/'routed.def',plan)
        if not points:
            raise ValueError('No matching MET1 pin access. Preserve this attempt and inspect the markers.')
        files.extend([Path(access.__file__),script,stage/'routed.def',plan])
        commands+=f'set ACCESS_SCRIPT {{{script}}}\nset ACCESS_PLAN {{{plan}}}\n'
    config.write_text(commands)
    shutil.copy2(flow,out/'executed_flow.tcl')
    inputs=manifest(out,[*files,config,out/'executed_flow.tcl'])
    text=run([tool('openroad'),'-threads','8','-exit',flow],out/'flow.log',env=dict(os.environ,DETAIL_CONFIG=str(config)))
    assert 'DETAIL_COMPLETE' in text
    assert sha(out/'routed.v')==sha(stage/'routed.v'), 'Signal netlist changed during geometry repair'
    if a.avoid_marked_access:
        assert f'REMOVED_ACCESS_GUARDS {len(points)}' in text.splitlines()
    verify(inputs);verify(json.loads((stage/'inputs.json').read_text()))
    for name,digest in prior['artifacts'].items():assert sha(stage/name)==digest,name
    count=(out/'drc.rpt').read_text().count('violation type:')
    dump(out/'results.json',{'status':'ROUTED_REQUIRES_INDEPENDENT_CHECK','completed':True,
        'router_drc_count':count,'parent_run':a.parent,'pdk_inputs_sha256':sha(out/'inputs.json'),
        'artifacts':{p.name:sha(p) for p in out.iterdir() if p.is_file() and p.name not in ['results.json','inputs.json']},
        'scope':'Signal geometry repair with unchanged cells and logical nets. Parent global-route RC estimate retained; no extraction or signoff.'})
    print('DETAIL_REPAIR_ROUTED',count,flush=True)
if __name__=='__main__':main()
