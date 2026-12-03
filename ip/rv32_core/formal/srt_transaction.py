#!/usr/bin/env python3
"""Bind the proven SRT invariants to exact bit-vector transaction relations.

All queries consume the original proved sequence SMT model. Its posedge
assertions are sampled into the successor state, so `_a t` constrains the
pre-edge values in s through the real `_t s t` relation. No result contract,
quotient equation, or operand restrictions are assumed.
"""
import json
from pathlib import Path
import subprocess
import sys
from srt_math import ROOT,OUT as COMPONENT,TOOLS,sha

OUT=ROOT/'build/rv32_core/formal_srt_transaction'
Z3=TOOLS/'z3'

def n(name,s='s'):return f'(|rv32_srt4_n {name}| {s})'
def g(name,s='s'):return n('formal_sequence.formal_'+name,s)
def bv(v,w):return f'(_ bv{v%(1<<w)} {w})'
def eq(a,b):return f'(= {a} {b})'
def op(o,*xs):return '('+o+' '+' '.join(xs)+')'
def both(xs):return op('and',*xs) if xs else 'true'
def se(x,k):return f'((_ sign_extend {k}) {x})'
def ze(x,k):return f'((_ zero_extend {k}) {x})'
def lo(x,w):return f'((_ extract {w-1} 0) {x})'
def ite(c,a,b):return op('ite',c,a,b)
def phase(k,s='s'):return eq(n('state',s),bv(k,4))
def zero(x,w):return eq(x,bv(0,w))
def neg(x):return op('not',x)
def add(a,b):return op('bvadd',a,b)
def sub(a,b):return op('bvsub',a,b)
def shl(x,sh):return op('bvshl',x,sh)
def stable(names):return [eq(n(x,'t'),n(x)) for x in names]
def ghoststable(names):return [eq(g(x,'t'),g(x)) for x in names]


def branches():
    tasks={}
    accepted=['a','b','ma','mb','sa','sb','rem']
    def put(name,cond,goal,invariants=True):tasks[name]=dict(conditions=cond,goals=goal,invariants=invariants)
    def active(k):return [neg(n('reset')),phase(k)]
    na=both([n('is_signed'),eq(f'((_ extract 31 31) {n("a")})','#b1')])
    nb=both([n('is_signed'),eq(f'((_ extract 31 31) {n("b")})','#b1')])
    put('accept',active(0)+[n('start')],
        [eq(g('a','t'),n('a')),eq(g('b','t'),n('b')),
         eq(g('sa','t'),na),eq(g('sb','t'),nb),eq(g('rem','t'),n('want_remainder')),
         eq(g('ma','t'),ite(na,op('bvneg',n('a')),n('a'))),
         eq(g('mb','t'),ite(nb,op('bvneg',n('b')),n('b'))),
         eq(n('state','t'),ite(zero(n('b'),32),bv(7,4),bv(1,4))),
         op('=>',zero(n('b'),32),eq(n('result','t'),ite(n('want_remainder'),n('a'),bv(-1,32))))],False)
    put('absolute',active(1),[phase(2,'t'),eq(n('magnitude_a','t'),g('ma')),
                            eq(n('magnitude_b','t'),g('mb'))]+ghoststable(accepted))
    short=op('bvult',g('ma'),g('mb'))
    put('normalize',active(2),[eq(n('state','t'),ite(short,bv(6,4),bv(3,4))),
          op('=>',short,both([eq(n('unsigned_quotient','t'),bv(0,32)),eq(n('unsigned_remainder','t'),g('ma'))])),
          neg(zero(g('mb'),32))]+ghoststable(accepted))
    c=n('initial_negative')
    put('initial',active(3),[phase(4,'t'),eq(g('steps','t'),bv(0,6)),
          eq(g('q','t'),ite(c,bv(1,36),bv(0,36))),
          eq(g('scaled','t'),ite(c,ze(n('divisor'),40),bv(0,72)))]+
          stable(['divisor','shift'])+ghoststable(accepted))
    put('iterate',active(4),[
          eq(n('state','t'),ite(eq(g('steps'),bv(15,6)),bv(5,4),bv(4,4))),
          op('bvult',g('steps'),bv(16,6)),eq(g('steps','t'),add(g('steps'),bv(1,6))),
          op('bvsge',n('digit'),bv(-2,3)),op('bvsle',n('digit'),bv(2,3)),
          eq(se(g('q','t'),4),add(shl(se(g('q'),4),bv(2,40)),se(n('digit'),37))),
          eq(se(g('scaled','t'),8),add(shl(se(g('scaled'),8),bv(2,80)),se(g('digit_product'),8))),
          *[op('=>',eq(n('digit'),bv(d,3)),
               eq(g('digit_product'),op('bvmul',bv(d,72),ze(n('divisor'),40)))) for d in range(-2,3)]
          ]+stable(['divisor','shift'])+ghoststable(accepted))
    r=se(n('partial'),28);d=ze(n('divisor'),32)
    sign=eq(f'((_ extract 35 35) {n("partial")})','#b1')
    rc=ze(n('corrected_remainder'),28);shift=ze(n('shift'),59)
    put('correct',active(5),[phase(6,'t'),eq(g('steps'),bv(16,6)),
          neg(zero(g('mb'),32)),eq(d,shl(ze(g('mb'),32),shift)),
          eq(ze(g('processed'),16),shl(ze(g('ma'),48),ze(n('shift'),75))),
          eq(add(se(g('scaled'),8),se(n('partial'),44)),ze(g('processed'),16)),
          eq(rc,add(r,ite(sign,d,bv(0,64)))),op('bvult',rc,d),
          eq(ze(n('unsigned_remainder','t'),32),op('bvlshr',rc,shift)),
          eq(rc,shl(ze(n('unsigned_remainder','t'),32),shift)),
          eq(n('unsigned_quotient','t'),sub(lo(g('q'),32),ite(sign,bv(1,32),bv(0,32))))
          ]+stable(['divisor','shift'])+ghoststable(accepted))
    mag=ite(g('rem'),n('unsigned_remainder'),n('unsigned_quotient'))
    negative=ite(g('rem'),g('sa'),op('xor',g('sa'),g('sb')))
    put('sign',active(6),[phase(7,'t'),eq(n('result','t'),ite(negative,op('bvneg',mag),mag))]+
          ghoststable(accepted))
    put('hold',active(7)+[neg(n('consume'))],[phase(7,'t'),eq(n('result','t'),n('result'))]+ghoststable(accepted),False)
    put('consume',active(7)+[n('consume')],[phase(0,'t')],False)
    put('idle',active(0)+[neg(n('start'))],[phase(0,'t')],False)
    put('reset',[n('reset')],[phase(0,'t'),zero(n('result','t'),32)],False)
    put('ready_decode',[],[eq(n('ready'),phase(7)),eq(n('ready','t'),phase(7,'t'))],False)
    return tasks


def query(model,task,premise=False,negative=False):
    text='(set-option :timeout 60000)\n'+model+'\n'
    for s in ['s','t']:
        text+=f'(declare-fun {s} () |rv32_srt4_s|)\n(assert (|rv32_srt4_h| {s}))\n'
        # Sampling convention only. Initial-reset assumptions do not constrain
        # arbitrary transactions here; they are used only by the prior proof.
        text+='(assert '+neg(n('clk',s))+')\n'
    text+='(assert (|rv32_srt4_t| s t))\n'
    if task['invariants']:
        text+='(assert '+g('initialized')+')\n(assert (|rv32_srt4_a| t))\n'
    text+='(assert '+both(task['conditions'])+')\n'
    if not premise:text+='(assert (not '+both(task['goals'])+'))\n'
    text+='(check-sat)\n'
    if negative:text+='(get-value ('+n('result','t')+' '+n('result')+'))\n'
    return text


def run_query(name,text,expected):
    path=OUT/(name+'.smt2');path.write_text(text)
    run=subprocess.run([Z3,path],capture_output=True,text=True,timeout=75)
    log=path.with_suffix('.log');log.write_text(run.stdout+run.stderr)
    assert run.returncode==0 and run.stdout.splitlines()[0]==expected and not run.stderr,(name,run.stdout,run.stderr)
    assert '(error ' not in run.stdout
    return dict(name=name,status=expected,input_sha256=sha(path),log_sha256=sha(log))


def main():
    subprocess.run([sys.executable,str(Path(__file__).with_name('srt_audit.py'))],cwd=ROOT,check=True)
    report_path=COMPONENT/'results.json';report=json.loads(report_path.read_text())
    sequence=next(x for x in report['checks'] if x['name']=='sequence')
    model_path=COMPONENT/'sequence/model/design_smt2.smt2'
    assert sequence['status']=='PASS' and sha(model_path)==sequence['model_sha256']
    model=model_path.read_text();OUT.mkdir(parents=True,exist_ok=True)
    checks=[]
    for name,task in branches().items():
        for premise in [False,True]:
            checks.append(run_query(name+('_premise' if premise else ''),query(model,task,premise),
                                    'sat' if premise else 'unsat'))
        print('SRT_TRANSACTION',name,'PASS',flush=True)
    task=dict(branches()['hold']);task['goals']=[eq(n('result','t'),add(n('result'),bv(1,32)))]
    checks.append(run_query('negative_result',query(model,task,negative=True),'sat'))
    from booth_conservation import parse
    pairs=parse('\n'.join((OUT/'negative_result.log').read_text().splitlines()[1:]));vals=[int(v[2:],16) for _,v in pairs]
    assert len(vals)==2 and vals[0]==vals[1] and vals[0]!=(vals[1]+1)%(1<<32)
    result=dict(status='PASS_ACTUAL_SRT_BRIDGES',queries=checks,
        sources={str(p):sha(p) for p in [report_path,model_path,Path(__file__),Path(__file__).with_name('srt_audit.py')]},
        sampling='Proven posedge assertions in successor t constrain source s through the exact transition; no result equation is assumed.',
        full_core_m_closed=False,pending='Compose exact non-overflow recurrences with integer quotient uniqueness, then bind full-core retirement.')
    (OUT/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print('SRT_TRANSACTION_BRIDGES_PASS')

if __name__=='__main__':main()
