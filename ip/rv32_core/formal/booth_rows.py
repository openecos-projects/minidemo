#!/usr/bin/env python3
"""Prove and bind full-width Booth row contracts in the actual SMT model."""
import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
from booth_math import ROOT,RTL,ADDER,PROPERTIES,TOOLS,sha

OUT=ROOT/'build/rv32_core/formal_booth_rows'
Z3=TOOLS/'z3'
MUTATIONS={
    'negative_correction': ('assign rows[17][bitnum]=negative[bitnum/2];', "assign rows[17][bitnum]=1'b0;"),
    'negative_digit': ("ob_bits[2+:3]==4 ? -64'd2", "ob_bits[2+:3]==4 ? 64'd2"),
}


def observations():
    obs={f'ob_row{k}':f'rows[{k}]' for k in range(18)}
    for k in range(17):
        code=f'ob_bits[{2*k}+:3]'
        obs[f'ob_expected{k}']=f'formal_rows.row[{k}].expected'
        obs[f'ob_fix{k}']=f'formal_rows.row[{k}].fixup'
        obs[f'ob_weighted{k}']=f'formal_rows.row[{k}].expected<<{2*k}'
        obs[f'ob_digit{k}']=(f'({code}==1 || {code}==2) ? 64\'d1 : {code}==3 ? 64\'d2 : '
                             f'{code}==4 ? -64\'d2 : ({code}==5 || {code}==6) ? -64\'d1 : 64\'d0')
    for k in range(18):obs[f'ob_corr{k}']=f'formal_rows.correction[{k}]'
    obs.update(ob_a='multiplicand',ob_b="{{32{sb && operand_b[31]}},operand_b}",
               ob_bits='multiplier_bits',ob_operand_a='operand_a',ob_operand_b='operand_b',ob_sa='sa',ob_sb='sb')
    return obs


def instrument(name):
    original=RTL.read_text();obs=observations()
    ports=',\n'+',\n'.join('    output wire [63:0] '+n for n in obs)
    anchor='output logic [63:0] result'
    assert original.count(anchor)==original.count('endmodule')==1
    extra='\nlocalparam integer FORMAL_PART=1;\n'+PROPERTIES.read_text()+'\n'
    extra+='\n'.join(f'assign {n}={v};' for n,v in obs.items())+'\n'
    extra+='wire [63:0] ob_recode_sum='+'+'.join(f'(ob_digit{k}<<{2*k})' for k in range(17))+';\n'
    extra+='always @* assert(ob_recode_sum==ob_b);\n'
    text=original.replace(anchor,anchor+ports).replace('endmodule',extra+'endmodule')
    assert text.replace(ports,'',1).replace(extra,'',1)==original
    if name in MUTATIONS:
        before,after=MUTATIONS[name];assert text.count(before)==1
        text=text.replace(before,after)
    return text


def tasks():
    return [dict(name='prove',mode='prove')]+[dict(name=n,mode='bmc') for n in MUTATIONS]


def config(task):
    files=[OUT/(task['name']+'.sv'),ADDER]
    engine='smtbmc bitwuzla' if task['mode']=='prove' else 'btor btormc'
    return (f"[options]\nmode {task['mode']}\ndepth 1\ntimeout 120\n[engines]\n{engine}\n"
            '[script]\nread -formal '+' '.join(map(str,files))+'\nprep -top rv32_booth_wallace\n'
            '[files]\n'+'\n'.join(map(str,files))+'\n')


def n(name):return f'(|rv32_booth_wallace_n {name}| s)'
def bv(value):return f'(_ bv{value%(1<<64)} 64)'
def add(x,y):return f'(bvadd {x} {y})'
def shift(x,k):return f'(bvshl {x} {bv(k)})'
def equal(x,y):return f'(= {x} {y})'


def targets():
    row=[];digits=[]
    for k in range(17):
        row += [equal(add(n(f'ob_row{k}'),n(f'ob_fix{k}')),n(f'ob_weighted{k}')),
                equal(n(f'ob_weighted{k}'),shift(n(f'ob_expected{k}'),2*k)),
                equal(n(f'ob_corr{k+1}'),add(n(f'ob_corr{k}'),n(f'ob_fix{k}')))]
        code=f'((_ extract {2*k+2} {2*k}) {n("ob_bits")})'
        for c,d in enumerate([0,1,1,2,-2,-1,-1,0]):
            digits.append(f'(or (distinct {code} (_ bv{c} 3)) (and '
                          f'{equal(n(f"ob_expected{k}"),f"(bvmul {n('ob_a')} {bv(d)})")} '
                          f'{equal(n(f"ob_digit{k}"),bv(d))}))')
    row += [equal(n('ob_row17'),n('ob_corr17')),equal(n('ob_corr0'),bv(0))]
    total=bv(0)
    for k in range(17):total=add(total,shift(n(f'ob_digit{k}'),2*k))
    operands=[]
    for suffix in ['a','b']:
        base=n('ob_operand_'+suffix)
        sign=f'(and (= {n("ob_s"+suffix)} {bv(1)}) (= ((_ extract 31 31) {base}) #b1))'
        extension=f'(concat (ite {sign} #xffffffff #x00000000) ((_ extract 31 0) {base}))'
        operands += [equal(n('ob_'+suffix),extension),f'(bvule {base} {bv(0xffffffff)})',
                     f'(bvule {n("ob_s"+suffix)} {bv(1)})']
    return {'row_links':'(and '+' '.join(row)+')',
            'digit_products':'(and '+' '.join(digits)+')',
            'recode_sum':equal(total,n('ob_b')),
            'operand_extension':'(and '+' '.join(operands)+')'}


def query(model,target=None,values=False):
    # The input assertion conjunction is accepted only after its exact model
    # has passed independent base/induction proof. No transition or init
    # restriction narrows arbitrary combinational data here. The one source
    # assumption is Yosys's clock sampling convention, audited separately.
    text='(set-option :timeout 30000)\n'+model+'\n(declare-fun s () |rv32_booth_wallace_s|)\n'
    text+='(assert (|rv32_booth_wallace_h| s))\n(assert (|rv32_booth_wallace_u| s))\n'
    text+='(assert (|rv32_booth_wallace_a| s))\n'
    if target is not None:text+='(assert (not '+target+'))\n'
    text+='(check-sat)\n'
    if values:
        text+='(get-value ('+' '.join(n(x) for x in ['ob_a','ob_bits','ob_row0','ob_fix0','ob_weighted0'])+'))\n'
    return text


def bridge():
    job=OUT/'prove'
    assert (job/'status').read_text().split()[0]=='PASS'
    model=(job/'model/design_smt2.smt2').read_text()
    jobs={**{name:(target,'unsat') for name,target in targets().items()},'premises':(None,'sat')}
    # A false consumer contract must be refuted by the same actual model.
    wrong=equal(add(n('ob_row0'),n('ob_fix0')),add(n('ob_weighted0'),bv(1)))
    jobs['negative_consumer']=(wrong,'sat')
    rows=[]
    for name,(target,expected) in jobs.items():
        cfg=OUT/(name+'.smt2');cfg.write_text(query(model,target,values=name=='negative_consumer'))
        run=subprocess.run([Z3,cfg],capture_output=True,text=True,timeout=40)
        log=OUT/(name+'.log');log.write_text(run.stdout+run.stderr)
        assert run.returncode==0 and run.stdout.splitlines()[0]==expected and not run.stderr and '(error ' not in run.stdout,(name,run.stdout,run.stderr)
        rows.append(dict(name=name,status=expected,input_sha256=sha(cfg),log_sha256=sha(log)))
        print('BOOTH_ROW_BRIDGE',name,expected,flush=True)
    return rows


def sources():return [RTL,ADDER,PROPERTIES,Path(__file__).resolve()]


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    hashes={str(p):sha(p) for p in sources()}
    env=dict(os.environ,PATH=str(TOOLS)+':'+os.environ['PATH'])
    def run(task):
        source=OUT/(task['name']+'.sv');source.write_text(instrument(task['name']))
        cfg=source.with_suffix('.sby');cfg.write_text(config(task))
        with cfg.with_suffix('.run.log').open('w') as log:
            proc=subprocess.run(['sby','-f',cfg],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        job=cfg.with_suffix('');status=(job/'status').read_text().split()[0]
        model=job/'model'/('design_smt2.smt2' if task['mode']=='prove' else 'design_btor.btor')
        print('BOOTH_ROWS',task['name'],status,flush=True)
        return dict(task,status=status,returncode=proc.returncode,source_sha256=sha(source),
                    config_sha256=sha(cfg),model_sha256=sha(model),log_sha256=sha(job/'logfile.txt'),
                    witnesses={p.name:sha(p) for p in sorted((job/'engine_0').glob('trace*.wit'))})
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:rows=list(ex.map(run,tasks()))
    partial=dict(sources=hashes,checks=rows)
    (OUT/'results.json').write_text(json.dumps(partial,indent=2)+'\n')
    assert all(r['status']==('PASS' if r['name']=='prove' else 'FAIL') and
               r['returncode']==(0 if r['name']=='prove' else 2) for r in rows)
    partial['bridge']=bridge()
    assert hashes=={str(p):sha(p) for p in sources()}
    (OUT/'results.json').write_text(json.dumps(partial,indent=2)+'\n')


if __name__=='__main__':main()
