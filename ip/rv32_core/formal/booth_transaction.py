#!/usr/bin/env python3
"""Compose an actual Booth product theorem through its registered datapath.

One-step queries use the real SMT transition relation, with no mathematical
result assumptions and no asserted DUT properties. Phase hypotheses are branch
conditions, not restrictions on transaction inputs. The existing induction
proof establishes reachable phases and the request/response lifetime.
"""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from booth_math import ROOT,OUT as COMPONENT,TOOLS,sha
from booth_conservation import MOD,SMT,PREFIX
from booth_product import OUT as PRODUCT

OUT=ROOT/'build/rv32_core/formal_booth_transaction'
Z3=TOOLS/'z3'


def n(name,state):return f'(|rv32_booth_wallace_n {name}| {state})'
def eq(a,b):return f'(= {a} {b})'
def con(parts):return '(and '+' '.join(parts)+')' if parts else 'true'
def state_is(v,k):return eq(n('state',v),f'(_ bv{k} 3)')


def branches():
    tasks={}
    # All stages are sampled immediately before their active clock edge.
    for phase in range(4):
        cond=[f'(not {n("reset","s")})',state_is('s',phase)]
        goal=[state_is('t',phase+1)]
        if phase==0:
            cond.append(n('start','s'))
            goal += [eq(n(to,'t'),n(fr,'s')) for to,fr in
                     [('operand_a','a'),('operand_b','b'),('sa','signed_a'),('sb','signed_b')]]
        else:
            goal += [eq(n(x,'t'),n(x,'s')) for x in ['operand_a','operand_b','sa','sb']]
        if phase==1:goal += [eq(n(f'stage1[{k}]','t'),n(f'level2[{k}]','s')) for k in range(8)]
        if phase==2:goal += [eq(n('sum_row','t'),n('level6[0]','s')),eq(n('carry_row','t'),n('level6[1]','s'))]
        if phase==3:goal += [eq(n('result','t'),n('product','s')),n('ready','t')]
        tasks[f'step{phase}']=(cond,goal)
    tasks['reset']=([n('reset','s')],[state_is('t',0),f'(not {n("ready","t")})',eq(n('result','t'),'(_ bv0 64)')])
    tasks['idle']=([f'(not {n("reset","s")})',state_is('s',0),f'(not {n("start","s")})'],
                   [state_is('t',0),f'(not {n("ready","t")})'])
    tasks['hold']=([f'(not {n("reset","s")})',state_is('s',4),f'(not {n("consume","s")})'],
                   [state_is('t',4),n('ready','t'),eq(n('result','t'),n('result','s'))])
    tasks['consume']=([f'(not {n("reset","s")})',state_is('s',4),n('consume','s')],
                      [state_is('t',0),f'(not {n("ready","t")})'])
    tasks['ready_decode']=([],[eq(n('ready','s'),state_is('s',4)),eq(n('ready','t'),state_is('t',4))])
    return tasks


def query(model,condition,goal,negative=False):
    text='(set-option :timeout 30000)\n'+model+'\n'
    for s in ['s','t']:
        text+=f'(declare-fun {s} () |rv32_booth_wallace_s|)\n(assert (|rv32_booth_wallace_h| {s}))\n'
    text+='(assert (|rv32_booth_wallace_t| s t))\n(assert '+con(condition)+')\n'
    if goal is not None:text+='(assert (not '+con(goal)+'))\n'
    text+='(check-sat)\n'
    if negative:text+='(get-value ('+n('product','s')+' '+n('result','t')+'))\n'
    return text


def normalize(p):return {n:c%MOD for n,c in p.items() if c%MOD}


def sum_certificate(stages):
    # Each row is a proved relation oriented output minus inputs. Time labels
    # prevent accidental cancellation of equal signal names at different clocks.
    equations=[]
    for stage in stages:
        time=1 if stage['stage']<=2 else 2
        equations.append({f'{name}@{time}':coefficient for name,coefficient in stage['conserved_sum'].items()})
    equations += [{f'stage1[{k}]@2':1,f'level2[{k}]@1':-1} for k in range(8)]
    equations += [{'sum_row@3':1,'level6[0]@2':-1},
                  {'carry_row@3':1,'level6[1]@2':-1},
                  {'product@3':1,'sum_row@3':-1,'carry_row@3':-1},
                  {'result@4':1,'product@3':-1}]
    expected={'result@4':1,**{f'rows[{k}]@1':-1 for k in range(18)}}
    return equations,expected


def check_sum(equations,expected):
    result=Counter()
    for p in equations:result.update(p)
    assert normalize(result)==normalize(expected),(normalize(result),normalize(expected))


def main():
    # These validators replay the exact RTL proofs/bridges and check their
    # input hashes before any cross-component result is accepted.
    for validator in ['booth_product.py','booth_conservation.py']:
        subprocess.run([sys.executable,str(Path(__file__).with_name(validator))],cwd=ROOT,check=True)
    component=json.loads((COMPONENT/'results.json').read_text())
    transfer=next(r for r in component['checks'] if r['name']=='transfer')
    model_path=COMPONENT/'transfer/model/design_smt2.smt2'
    assert transfer['status']=='PASS' and sha(model_path)==transfer['model_sha256']
    model=model_path.read_text()
    smt=SMT(model)
    for signal in ['operand_a','operand_b','a','b']:
        assert smt.sorts[PREFIX+'_n '+signal+'|']==('_','BitVec','32')
    for signal in ['sa','sb','signed_a','signed_b','ready','reset','start','consume']:
        assert smt.sorts[PREFIX+'_n '+signal+'|']=='Bool'
    assert smt.sorts[PREFIX+'_n state|']==('_','BitVec','3')
    for signal in ['product','result','sum_row','carry_row','level6[0]','level6[1]']+[
            f'{stem}[{k}]' for stem in ['level2','stage1'] for k in range(8)]:
        assert smt.sorts[PREFIX+'_n '+signal+'|']==('_','BitVec','64'),signal
    OUT.mkdir(parents=True,exist_ok=True);results=[]
    for name,(conditions,goal) in branches().items():
        for premise in [False,True]:
            tag=name+('_premise' if premise else '')
            cfg=OUT/(tag+'.smt2');cfg.write_text(query(model,conditions,None if premise else goal))
            run=subprocess.run([Z3,cfg],capture_output=True,text=True,timeout=40)
            log=OUT/(tag+'.log');log.write_text(run.stdout+run.stderr)
            expected='sat' if premise else 'unsat'
            assert run.returncode==0 and run.stdout.strip()==expected and not run.stderr,(name,run.stdout,run.stderr)
            results.append(dict(name=tag,status=expected,input_sha256=sha(cfg),log_sha256=sha(log)))
        print('BOOTH_TRANSACTION',name,'PASS',flush=True)
    condition,_=branches()['step3']
    wrong=[eq(n('result','t'),f'(bvadd {n("product","s")} (_ bv1 64))')]
    cfg=OUT/'negative_result.smt2';cfg.write_text(query(model,condition,wrong,negative=True))
    run=subprocess.run([Z3,cfg],capture_output=True,text=True,timeout=40)
    log=OUT/'negative_result.log';log.write_text(run.stdout+run.stderr)
    assert run.returncode==0 and run.stdout.splitlines()[0]=='sat' and not run.stderr
    from booth_conservation import parse
    pairs=parse('\n'.join(run.stdout.splitlines()[1:]));vals=[int(v[2:],16) for _,v in pairs]
    assert len(vals)==2 and vals[0]==vals[1] and vals[1]!=(vals[0]+1)%MOD
    results.append(dict(name='negative_result',status='sat',input_sha256=sha(cfg),log_sha256=sha(log)))
    conservation_path=ROOT/'build/rv32_core/formal_booth_conservation/results.json'
    conserved=json.loads(conservation_path.read_text());assert conserved['status']=='PASS'
    assert 'final' in conserved
    equations,expected=sum_certificate(conserved['stages']);check_sum(equations,expected)
    broken=[dict(p) for p in equations]
    broken[6]['level2[0]@2']=broken[6].pop('level2[0]@1')
    try:check_sum(broken,expected)
    except AssertionError:pass
    else:raise AssertionError('accepted a wrong-cycle connection')
    product_path=PRODUCT/'results.json';product=json.loads(product_path.read_text())
    assert product['status']=='PASS_ROW_PRODUCT'
    # The component sources all restore the same production RTL byte-for-byte;
    # no behavioral replacement or undeclared arithmetic premise is introduced.
    result=dict(status='PASS_MULTIPLIER_RESULT',validator_sha256=sha(Path(__file__)),
                dependencies={str(p):sha(p) for p in [COMPONENT/'results.json',model_path,conservation_path,product_path,
                                                     Path(__file__).with_name('booth_conservation.py')]},
                transition_queries=results,cycle_equations=equations,cycle_conclusion=expected,
                negative_controls=['actual_result_plus_one','wrong_cycle_alias'],
                proved='Every completed, non-aborted transaction of the actual rv32_booth_wallace returns the BV64 product of the accepted 32-bit operands with their accepted signedness controls. A reset cancels the transaction; arbitrary output backpressure preserves the result.',
                derivation=[
                    'Actual transition: IDLE/start latches operand_a/b and sa/sb and enters BOOTH.',
                    'At BOOTH, the actual row-product certificate gives sum(rows) == extended A*B modulo 2^64.',
                    'Actual compression clauses, cross-clock register equalities and final-adder clause cancel to result@4 == sum(rows@1) modulo 2^64.',
                    'No stalls in BOOTH/WALLACE/FINAL; reset aborts from every state. DONE holds the result or consumes it. The original unbounded transfer induction proves the phase lifetime from initial reset.',
                ],
                full_core_m_closed=False,pending='Complete SRT result certificate and bind both actual unit results to the full-core M retirement and RVFI contracts.')
    (OUT/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print('BOOTH_MULTIPLIER_RESULT_PASS temporal_branches=9 full_core_m_closed=False')


if __name__=='__main__':main()
