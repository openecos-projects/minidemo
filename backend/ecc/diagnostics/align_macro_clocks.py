#!/usr/bin/env python3
"""Propose minimal R0 SRAM shifts that put the CLK center on a MET2 X track.

No macro view or blockage is changed. The output is an ECC macro.placements
parameter for a separately forked experiment; rerun all downstream checks.
"""
import argparse
from decimal import Decimal as D, ROUND_HALF_UP
import gzip
import hashlib
import json
from pathlib import Path
import re
import tomllib


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('project',type=Path);p.add_argument('def_file',type=Path);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();inputs=json.loads((args.project/'inputs.json').read_text())
    config=tomllib.loads((args.project/'ecc.toml').read_text())
    lefs=[Path(x) for x in config['pdk']['overrides']['lefs'] if x.endswith('_ports.lef')]
    if len(lefs)!=1: raise ValueError('expected one SRAM LEF')
    lef=lefs[0]
    if sha(lef)!=inputs['view_sha256'][str(lef)]:raise ValueError('SRAM LEF changed')
    s=lef.read_text();master=re.search(r'^MACRO (\S+)',s,re.M)[1]
    pin=s.split('\nPIN CLK\n')[1].split('END CLK')[0]
    met2=pin.split('LAYER MET2 ;')[1].split('LAYER')[0]
    rectangles=re.findall(r'RECT\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)',met2)
    if len(rectangles)!=1:raise ValueError('expected one MET2 CLK rectangle')
    x0,y0,x1,y1=map(D,rectangles[0]);clk_x=(x0+x1)/2
    text=gzip.open(args.def_file,'rt').read() if args.def_file.suffix=='.gz' else args.def_file.read_text()
    units=D(re.search(r'UNITS DISTANCE MICRONS (\d+)',text)[1])
    tracks=re.findall(r'TRACKS X (\d+) DO \d+ STEP (\d+) LAYER MET2\s*;',text)
    if len(tracks)!=1:raise ValueError('expected one MET2 X track pattern')
    offset,pitch=(D(x)/units for x in tracks[0])
    section=re.search(r'COMPONENTS \d+\s*;(.*?)END COMPONENTS',text,re.S)[1]
    placements=[];changes=[]
    for name,body in re.findall(r'^\s*-\s+(\S+)\s+'+re.escape(master)+r'\s+(.*?);',section,re.M|re.S):
        pos=re.search(r'\+ FIXED\s+\(\s*(\d+)\s+(\d+)\s*\)\s+(\S+)',body)
        if pos is None or pos[3]!='N':raise ValueError('this diagnostic supports fixed R0 macros only')
        x,y=D(pos[1])/units,D(pos[2])/units
        target=((x+clk_x-offset)/pitch).to_integral_value(rounding=ROUND_HALF_UP)*pitch+offset
        new_x=target-clk_x
        if abs(new_x-x)>pitch/2:raise ValueError('unexpected large shift')
        name=name.replace('\\[','[').replace('\\]',']')
        placements.append({'instance':name,'x':float(new_x),'y':float(y),'orientation':'R0'})
        changes.append({'instance':name,'old_x_um':str(x),'new_x_um':str(new_x),'shift_um':str(new_x-x),'clk_x_um':str(target)})
    if len(placements)!=inputs['macro_count_expected']:raise ValueError('macro count changed')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(placements,separators=(',',':'))+'\n')
    record={'scope':'proposed placement, not an accepted routing result','def_sha256':sha(args.def_file),'lef_sha256':sha(lef),
            'script_sha256':sha(Path(__file__)),'track_offset_um':str(offset),'track_pitch_um':str(pitch),
            'clk_met2_rect_um':list(map(str,[x0,y0,x1,y1])),'changes':changes,'parameter_sha256':sha(args.output)}
    args.output.with_suffix('.audit.json').write_text(json.dumps(record,indent=2)+'\n')
    print(f'Prepared {len(placements)} macro track alignments in {args.output}')


if __name__=='__main__':
    main()
