#!/usr/bin/env python3
"""Generate and geometrically audit a staggered bonding-pad proposal.

Output is a proposal, not a routed chip or approved package/bonding plan.
Uses only released CDG/PAD GDS/LEF, with ECC's bundled KLayout.
"""
import argparse
from collections import Counter
from decimal import Decimal as D
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_padframe import lef_cells, transform


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('project',type=Path);p.add_argument('def_file',type=Path)
    p.add_argument('--tool-internal',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();inputs=json.loads((args.project/'inputs.json').read_text())
    sys.path.insert(0,str(args.tool_internal.resolve()))
    import klayout.db as db
    def view(suffix):
        paths=[Path(v) for v in inputs['view_sha256'] if v.endswith(suffix)]
        if len(paths)!=1:raise ValueError('ambiguous view '+suffix)
        v=paths[0]
        if sha(v)!=inputs['view_sha256'][str(v)]:raise ValueError('view changed')
        return v
    io_lef=view('IC055L_GPIO3P3V_CDG_6M.lef');pad_lef=view('IC055L_PAD_1P6M_5IM_T4M2.lef')
    io_gds=view('IC055L_GPIO3P3V_CDG_6M_0901.gds');pad_gds=view('IC055L_PAD_1P6M_5IM_T4M2.gds')
    layermap=view('icsprout55.layermap')
    cells=lef_cells(io_lef);pad_cells=lef_cells(pad_lef)
    layout=db.Layout();layout.read(str(io_gds));layout.read(str(pad_gds))
    dbu=D(str(round(layout.dbu,12)))
    text=gzip.open(args.def_file,'rt').read() if args.def_file.suffix=='.gz' else args.def_file.read_text()
    units=D(re.search(r'UNITS DISTANCE MICRONS (\d+)',text)[1])
    section=re.search(r'COMPONENTS \d+\s*;(.*?)END COMPONENTS',text,re.S)[1]
    io=[]
    for name,master,body in re.findall(r'^\s*-\s+(\S+)\s+(\S+)(.*?);',section,re.S|re.M):
        if master not in cells:continue
        pos=re.search(r'\+ FIXED\s+\(\s*(\d+)\s+(\d+)\s*\)\s+(\S+)',body)
        if pos is None:raise ValueError('unfixed IO cell')
        io.append({'instance':name,'master':master,'placement':(D(pos[1])/units,D(pos[2])/units,pos[3])})
    targets={'PDBSDU':'PAD','PVDD1':'VDD','PVSS1':'VSS','PVDD2':'VDDD','PVSS2':'VSSD'}
    proposals=[]
    for orientation in ['N','W','S','E']:
        group=[v for v in io if v['placement'][2]==orientation and v['master'] in targets]
        group.sort(key=lambda v:v['placement'][0 if orientation in ['N','S'] else 1])
        for i,v in enumerate(group):
            proposals.append(v|{'bond_master':'PAD_P55_DUP_LINE_STAG_B' if i%2==0 else 'PAD_P55_DUP_STAG_T',
                               'pin':targets[v['master']]})
    if sum(v['master']=='PDBSDU' for v in proposals)!=inputs['io_count_expected']:
        raise ValueError('signal IO count changed')
    def trans(v):
        x,y,o=v['placement'];w,h=cells[v['master']]['size']
        rotation,dx,dy={'N':(0,x,y),'W':(1,x+h,y),'S':(2,x+w,y+h),'E':(3,x,y+w)}[o]
        return db.Trans(rotation,False,round(dx/dbu),round(dy/dbu))
    layers={}
    for words in (line.split() for line in layermap.read_text().splitlines()):
        if len(words)==4 and words[1]=='drawing' and (words[0].startswith('MET') or words[0] in ['T4M2','RDL']):
            index=layout.find_layer(int(words[2]),int(words[3]))
            if index is not None:layers[words[0]]=index
    shapes={name:{layer:db.Region(layout.cell(name).begin_shapes_rec(index)).merged() for layer,index in layers.items()}
            for name in ['PAD_P55_DUP_LINE_STAG_B','PAD_P55_DUP_STAG_T']}
    top=layout.create_cell('CDG_BONDING_PROPOSAL_NOT_SIGNOFF')
    for v in io:top.insert(db.CellInstArray(layout.cell(v['master']).cell_index(),trans(v)))
    metal=[];missing_landing=[]
    for v in proposals:
        if pad_cells[v['bond_master']]['size']!=cells[v['master']]['size']:raise ValueError('overlay dimensions differ')
        top.insert(db.CellInstArray(layout.cell(v['bond_master']).cell_index(),trans(v)))
        regions={layer:r.transformed(trans(v)) for layer,r in shapes[v['bond_master']].items()};metal.append(regions)
        # The released IO and PAD abstract share this exact M4 landing rectangle.
        landing=(D('4.5'),D('68.6'),D('25.5'),D('72.415'))
        pin=cells[v['master']]['pins'][v['pin']]
        if ('MET4',landing) not in pin:raise ValueError('IO lacks expected landing '+v['instance'])
        absolute=transform(landing,cells[v['master']]['size'],v['placement'])
        box=db.Box(*(round(z/dbu) for z in absolute))
        if not (db.Region(box)-regions['MET4']).is_empty():missing_landing.append(v['instance'])
    intersections=[]
    for i,a in enumerate(metal):
        for j in range(i+1,len(metal)):
            for layer,region in a.items():
                overlap=region & metal[j][layer]
                if not overlap.is_empty():
                    intersections.append({'a':proposals[i]['instance'],'b':proposals[j]['instance'],'layer':layer,
                                          'area_um2':float(D(overlap.area())*dbu*dbu)})
    # Conservative contact check: any PAD-to-IO metal intersection must lie
    # within the intended LEF pin. Global PG nets may contact their matching
    # pin on adjacent IOs; a signal may contact only its own PAD pin.
    io_metal={name:{layer:db.Region(layout.cell(name).begin_shapes_rec(index)).merged()
                   for layer,index in layers.items()} for name in {v['master'] for v in io}}
    forbidden_contacts=[]
    pg_names={'VDD','VSS','VDDD','VSSD'}
    for v,regions in zip(proposals,metal):
        for item in io:
            for layer,region in regions.items():
                other=io_metal[item['master']][layer].transformed(trans(item))
                if region.is_empty() or other.is_empty() or not region.bbox().overlaps(other.bbox()):continue
                overlap=region & other
                if overlap.is_empty():continue
                allowed=db.Region()
                if v['pin'] in pg_names or item['instance']==v['instance']:
                    for pin_layer,rect in cells[item['master']]['pins'].get(v['pin'],[]):
                        if pin_layer==layer:
                            absolute=transform(rect,cells[item['master']]['size'],item['placement'])
                            allowed.insert(db.Box(*(round(z/dbu) for z in absolute)))
                remaining=overlap-allowed
                if not remaining.is_empty():
                    forbidden_contacts.append({'pad':v['instance'],'io':item['instance'],'layer':layer,
                                               'area_um2':float(D(remaining.area())*dbu*dbu)})
    out=args.output;out.mkdir(parents=True,exist_ok=False)
    gds=out/'bonding-proposal.gds';layout.write(str(gds))
    record={'scope':'geometric placement proposal; not yet inserted into any ECC candidate',
            'input_def_sha256':sha(args.def_file),'views':{v.name:sha(v) for v in [io_lef,pad_lef,io_gds,pad_gds,layermap]},
            'script_sha256':sha(Path(__file__)),'klayout_version':db.__version__,
            'count':len(proposals),'masters':dict(Counter(v['bond_master'] for v in proposals)),
            'missing_landings':missing_landing,'pad_metal_overlaps':intersections,'gds_sha256':sha(gds),
            'pad_to_io_contacts_outside_intended_pins':forbidden_contacts,
            'placements':[{**v,'placement':[str(z) for z in v['placement']]} for v in proposals],
            'not_checked':['foundry pad spacing/bonding rules','device-level IO connectivity and internal opens',
                           'package pad map and wire bonding','full GDS DRC/LVS','ESD/current capacity']}
    (out/'audit.json').write_text(json.dumps(record,indent=2)+'\n')
    print({k:record[k] for k in ['scope','count','masters','missing_landings','pad_metal_overlaps']})
    print('PAD-to-IO contacts outside intended pins:',len(forbidden_contacts))


if __name__=='__main__':main()
