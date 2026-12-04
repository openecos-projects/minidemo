#!/usr/bin/env python3
"""Converge identical minimum-delay repair policy for both TIMER implementations."""
import argparse,json,re,subprocess,sys
from common import ROOT,IP,std_lib_dir,top

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--variant',choices=['legacy','reference','optimized'],required=True)
    p.add_argument('--opt',type=int,default=5);p.add_argument('--tag');a=p.parse_args();out=ROOT/'build/timer/eval'/(a.tag or a.variant+'_closed');out.mkdir(parents=True,exist_ok=True)
    hold={};resize={}
    for iteration in range(8):
        config=out/'hold.json';config.write_text(json.dumps(hold,indent=2)+'\n')
        sizes=out/'resize.json';sizes.write_text(json.dumps(resize,indent=2)+'\n')
        subprocess.run([sys.executable,str(IP/'eval/evaluate.py'),'--variant',a.variant,'--opt',str(a.opt),'--tag',a.tag or a.variant+'_closed','--repair','--hold',str(config),'--resize',str(sizes)],cwd=ROOT,check=True)
        result=json.loads((out/'results.json').read_text());rows=result['corners']
        assert all(r['setup_ns']>=0 for r in rows),rows
        drivers={n for row in rows for n in row['slew_drivers']}
        cells=json.loads((out/'mapped.json').read_text())['modules'][top(a.variant)]['cells']
        lib=(std_lib_dir()/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib').read_text()
        kinds=re.findall(r'cell \((\w+)\)',lib)
        for name in drivers:
            typ=cells[name]['type'];base,drive=re.match(r'(.+)X([0-9P]+)H7R$',typ).groups()
            candidates=[]
            for kind in kinds:
                m=re.fullmatch(re.escape(base)+r'X([0-9P]+)H7R',kind)
                if m and float(m[1].replace('P','.'))>float(drive.replace('P','.')):
                    candidates.append((float(m[1].replace('P','.')),kind))
            assert candidates,(name,typ)
            resize[name]=min(candidates)[1]
        names={n for row in rows for n in row['hold_candidates']}
        if not names and not drivers:
            assert all(r['hold_ns']>=0.025 for r in rows)
            assert all(r['rule_violations']==0 for r in rows)
            print('TIMER_CLOSED',a.variant,'iterations',iteration+1);return
        for name in names:hold[name]=hold.get(name,0)+3
    raise RuntimeError('TIMER hold repair did not converge')

if __name__=='__main__':main()
