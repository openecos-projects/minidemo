#!/usr/bin/env python3
"""Explore equivalent gate drives on an existing CX55 core mapping.

The RTL and reference mapping remain unchanged. Each candidate has its own
netlist and STA logs; final acceptance requires all seven corners and a Boolean
equivalence proof for every changed cell pair.
"""
import argparse,concurrent.futures,copy,hashlib,json,re,subprocess
from pathlib import Path
from evaluate import ROOT,OUT as REFERENCE,TT,STA,LIBDIR
OUT=ROOT/'build/rv32_core/tuned'


def run(args,log):
    r=subprocess.run(list(map(str,args)),cwd=ROOT,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=300)
    log.write_text(r.stdout)
    assert r.returncode==0 and not re.search(r'(^|\n)Error:',r.stdout),str(log)
    return r.stdout


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rounds',type=int,default=16)
    parser.add_argument('--seed',type=Path,help='resume from a candidate JSON; pins and Boolean functions are revalidated')
    args=parser.parse_args()
    assert args.rounds>0
    OUT.mkdir(parents=True,exist_ok=True)
    (OUT/'results.json').unlink(missing_ok=True)
    inputs=[Path(__file__).resolve(),REFERENCE/'results.json',REFERENCE/'netlist.v',*LIBDIR.glob('*nldm.lib'),*REFERENCE.glob('*.tcl')]
    inputs={str(p):sha(p) for p in inputs}
    reference=json.loads((REFERENCE/'results.json').read_text())
    for n,h in reference['sources'].items():assert sha(ROOT/n)==h,n
    base_netlist=REFERENCE/'netlist.v';base_hash=sha(base_netlist)
    run(['yosys','-Q','-T','-p',f'read_liberty -lib -ignore_miss_func {TT}; read_verilog {base_netlist}; hierarchy -check -top core_synth; write_json {OUT/"base.json"}'],OUT/'base.log')
    base=json.loads((OUT/'base.json').read_text());families={}
    seed=None
    if args.seed:
        seed=json.loads(args.seed.read_text())
        inputs[str(args.seed.resolve())]=sha(args.seed)
        assert seed['modules'].keys()==base['modules'].keys()
        for name,module in base['modules'].items():
            if name!='core_synth':assert seed['modules'][name]==module
        old=base['modules']['core_synth'];new=seed['modules']['core_synth']
        assert {k:v for k,v in old.items() if k!='cells'}=={k:v for k,v in new.items() if k!='cells'}
        assert old['cells'].keys()==new['cells'].keys()
        for name,cell in old['cells'].items():
            assert {k:v for k,v in cell.items() if k!='type'}=={k:v for k,v in new['cells'][name].items() if k!='type'}
    for name,module in base['modules'].items():
        match=re.fullmatch(r'(.*)X(\d+(?:P\d+)?)H7R',name)
        if not match or not match[1].startswith(('AND','OR','NAND','NOR','AO','OA','BUF','INV','MUX','XOR','XNOR')):continue
        if any(p['direction']=='inout' for p in module['ports'].values()):continue
        families.setdefault(match[1],[]).append((float(match[2].replace('P','.')),name))
    next_type={}
    for values in families.values():
        values.sort()
        for index,(_,small) in enumerate(values):
            for strength,big in values[index+1:]:
                if strength<=4 and base['modules'][small]['ports']==base['modules'][big]['ports']:
                    next_type[small]=big;break
    slow=['ss_cworst_1p08_m40','ss_rcworst_1p08_125']
    all_corners=[r['corner'] for r in reference['views']]
    def evaluate(name,design,corners):
        directory=OUT/name;directory.mkdir(exist_ok=True)
        net=directory/'netlist.v';source=directory/'netlist.json';source.write_text(json.dumps(design))
        run(['yosys','-Q','-T','-p',f'read_json {source}; hierarchy -check -top core_synth; check -assert; write_verilog -noattr -norename {net}; tee -o {directory/"stats.json"} stat -json -liberty {TT}'],directory/'write.log')
        views=[]
        for corner in corners:
            text=(REFERENCE/(corner+'.tcl')).read_text().replace(str(base_netlist),str(net))
            tcl=directory/(corner+'.tcl');tcl.write_text(text)
            log=run([STA,'-exit',tcl],directory/(corner+'.log'));view={'corner':corner}
            for label,end in [('SETUP','HOLD'),('HOLD','RULES')]:
                block=log.split(label+'\n')[-1].split(end+'\n')[0]
                view[label.lower()+'_ns']=min(map(float,re.findall(r'(-?\d+\.\d+)\s+slack \(',block)))
            view['rule_violations']=log.split('RULES\n')[-1].split('UNCONSTRAINED\n')[0].count('(VIOLATED)')
            warnings=[s for s in log.splitlines() if 'Warning:' in s]
            endpoints=log.split('CHECK_SETUP\n')[-1].split('SETUP\n')[0].split('unconstrained endpoints.\n')[-1].strip().splitlines()
            assert warnings==['Warning: There are 2 unconstrained endpoints.']
            assert {s.strip() for s in endpoints}=={'d_req_addr[0]','d_req_addr[1]'}
            view['unconstrained_audited']=True
            views.append(view)
        period=max(10-v['setup_ns'] for v in views)
        return {'name':name,'period_ns':period,'views':views,'safe':all(v['hold_ns']>=0 and v['rule_violations']==0 for v in views)}
    best=base;best_row=evaluate('reference',base,slow);history=[best_row]
    if seed:
        row=evaluate('seed',seed,slow);history.append(row)
        assert row['safe'] and row['period_ns']<=best_row['period_ns']
        best=seed;best_row=row
    stop_reason='round_limit'
    for iteration in range(args.rounds):
        worst=max(best_row['views'],key=lambda v:10-v['setup_ns'])['corner']
        log=(OUT/best_row['name']/(worst+'.log')).read_text().split('SETUP\n')[-1].split('HOLD\n')[0]
        # First two critical paths are enough to avoid resizing large cones
        # that do not constrain the measured period.
        log='Startpoint:'.join(log.split('Startpoint:')[:3])
        delays={}
        for delay,cell in re.findall(r'^\s*(\d+\.\d+)\s+\d+\.\d+\s+[\^v]\s+(\S+)/\S+\s+\(',log,re.M):
            if cell in best['modules']['core_synth']['cells']:
                kind=best['modules']['core_synth']['cells'][cell]['type']
                if kind in next_type:delays[cell]=max(delays.get(cell,0),float(delay))
        selected=sorted(delays,key=delays.get,reverse=True)[:10]
        if not selected:
            stop_reason='no_eligible_critical_gates';break
        proposals=[]
        for index,names in enumerate([[n] for n in selected]+[selected]):
            design=copy.deepcopy(best)
            for cell in names:
                item=design['modules']['core_synth']['cells'][cell];item['type']=next_type[item['type']]
            proposals.append((f'round{iteration}_{index}',design))
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            rows=list(pool.map(lambda args:evaluate(*args,slow),proposals))
        history.extend(rows)
        candidates=[(row,design) for row,(_,design) in zip(rows,proposals) if row['safe'] and row['period_ns']<best_row['period_ns']-0.005]
        if not candidates:
            stop_reason='no_safe_improvement_above_5ps';break
        best_row,best=min(candidates,key=lambda item:item[0]['period_ns'])
        print('CORE_DRIVE_TUNE',best_row['name'],round(best_row['period_ns'],4),flush=True)
    final=evaluate('accepted',best,all_corners)
    assert final['safe'] and all(v['setup_ns']>=0 for v in final['views'])
    assert base['modules'].keys()==best['modules'].keys()
    for name,module in base['modules'].items():
        if name!='core_synth':assert module==best['modules'][name]
    assert base['modules']['core_synth']['cells'].keys()==best['modules']['core_synth']['cells'].keys()
    assert {k:v for k,v in base['modules']['core_synth'].items() if k!='cells'}=={k:v for k,v in best['modules']['core_synth'].items() if k!='cells'}
    changes=[]
    for name,cell in base['modules']['core_synth']['cells'].items():
        current=best['modules']['core_synth']['cells'][name]
        assert {k:v for k,v in cell.items() if k!='type'}=={k:v for k,v in current.items() if k!='type'}
        if cell['type']!=current['type']:changes.append({'cell':name,'from':cell['type'],'to':current['type']})
    assert base['modules']['core_synth']['ports']==best['modules']['core_synth']['ports']
    pairs=sorted({(c['from'],c['to']) for c in changes});ports=[];body=[]
    for i,(old,new) in enumerate(pairs):
        old_ports=base['modules'][old]['ports'];assert old_ports==base['modules'][new]['ports'],(old,new)
        conns=[[],[]]
        for pin,data in old_ports.items():
            assert len(data['bits'])==1
            if data['direction']=='input':
                name=f'p{i}_{pin}';ports.append('input '+name)
                for c in conns:c.append(f'.{pin}({name})')
            else:
                assert data['direction']=='output'
                body.append(f'wire a{i}_{pin},b{i}_{pin}; always @* assert(a{i}_{pin}==b{i}_{pin});')
                conns[0].append(f'.{pin}(a{i}_{pin})');conns[1].append(f'.{pin}(b{i}_{pin})')
        body += [f'{old} a{i}('+','.join(conns[0])+');',f'{new} b{i}('+','.join(conns[1])+');']
    proof=OUT/'cells_equal.sv';proof.write_text('module cells_equal('+','.join(ports)+');\n'+'\n'.join(body)+'\nendmodule\n')
    log=run(['yosys','-Q','-T','-p',f'read_liberty -ignore_miss_func {TT}; read_verilog -formal {proof}; prep -flatten -top cells_equal; chformal -lower; sat -verify -prove-asserts'],OUT/'cells_equal.log')
    assert 'SUCCESS' in log
    assert sha(base_netlist)==base_hash
    for n,h in reference['sources'].items():assert sha(ROOT/n)==h,n
    assert inputs=={p:sha(Path(p)) for p in inputs},'input changed during tuning'
    stats=json.loads((OUT/'accepted/stats.json').read_text())['design']
    versions={'yosys':subprocess.check_output(['yosys','-V'],text=True).strip(),
              'opensta':subprocess.check_output([STA,'-version'],text=True).strip()}
    report={'reference':reference,'reference_netlist_sha256':base_hash,'script_sha256':sha(Path(__file__)),
            'inputs':inputs,'library_sha256':sha(TT),'history':history,'accepted':final,'changes':changes,
            'round_limit':args.rounds,'stop_reason':stop_reason,
            'tools':versions,'cell_count':stats['num_cells'],'area_um2':stats['area'],
            'proof_sha256':sha(proof),'proof_log_sha256':sha(OUT/'cells_equal.log'),
            'boolean_equivalence':'PASS','all_cell_connections_unchanged':True,'netlist_sha256':sha(OUT/'accepted/netlist.v')}
    (OUT/'results.json').write_text(json.dumps(report,indent=2)+'\n')
    print('CORE_DRIVE_TUNE_PASS',len(changes),'cells',round(final['period_ns'],4),'ns',flush=True)


if __name__=='__main__':main()
