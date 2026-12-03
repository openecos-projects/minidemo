#!/usr/bin/env python3
"""Bind the concrete unit-result formulas to the exact RVFI contract SMT.

The reused model contains the same m_isa_contract module independently proved
against all eight pinned instruction specifications. Only its hierarchy is
asserted; no boundary assertions or expected-result assumptions are imported.
"""
import json
from pathlib import Path
import subprocess
import sys
from m_isa_boundary import ROOT,OUT as BOUNDARY,TOOLS,sha
from srt_transaction import bv,eq,op,both,neg,ite,lo,ze

OUT=ROOT/'build/rv32_core/formal_m_contract_bind'

def n(name):return f'(|m_isa_contract_n {name}| s)'
def bit31(x):return eq(f'((_ extract 31 31) {x})','#b1')
def high(x):return f'((_ extract 63 32) {x})'
def sext32(x,sign):return op('concat',ite(sign,bv(-1,32),bv(0,32)),x)

def concrete(k,a,b):
    if k<4:
        sa=bit31(a) if k in [1,2] else 'false'
        sb=bit31(b) if k==1 else 'false'
        p=op('bvmul',sext32(a,sa),sext32(b,sb))
        return lo(p,32) if k==0 else high(p)
    na=bit31(a) if k%2==0 else 'false';nb=bit31(b) if k%2==0 else 'false'
    ma=ite(na,op('bvneg',a),a);mb=ite(nb,op('bvneg',b),b)
    magnitude=op('bvurem' if k>=6 else 'bvudiv',ma,mb)
    negative=na if k>=6 else op('xor',na,nb)
    signed=ite(negative,op('bvneg',magnitude),magnitude)
    return ite(eq(b,bv(0,32)),a if k>=6 else bv(-1,32),signed)


def instantiate(model,k):
    # Expand the exact pure SMT definitions, then substitute the four primary
    # input leaves. This is term evaluation, not a guessed replacement circuit.
    # Constant opcode specialization avoids bit-blasting duplicate 64-bit
    # multipliers behind an opaque state-sort input equality.
    from booth_conservation import parse
    defs={}
    declared={}
    for line in model.splitlines():
        if line.startswith('(define-fun |m_isa_contract'):
            ast=parse(line.split(' ; ')[0]);assert ast[0]=='define-fun'
            defs[ast[1]]=ast
        if line.startswith('(declare-fun |m_isa_contract#'):
            ast=parse(line.split(' ; ')[0]);declared[ast[1]]=ast[3]
    def port(name):return defs['|m_isa_contract_n '+name+'|'][4]
    a,b=port('a'),port('b');operation=port('operation')
    assert len(a)==len(b)==2 and a[1]==b[1]=='state'
    assert declared[a[0]]==declared[b[0]]==('_','BitVec','32')
    assert operation[0]=='concat' and operation[2][0]=='ite' and operation[2][2:]==('#b1','#b0')
    high,lowbit=operation[1],operation[2][1]
    assert high[1]==lowbit[1]=='state'
    assert declared[high[0]]==('_','BitVec','2') and declared[lowbit[0]]=='Bool'
    assert set(declared)=={a[0],b[0],high[0],lowbit[0]}
    leaves={a[0]:'A',b[0]:'B',high[0]:('_','bv'+str(k>>1),'2'),lowbit[0]:'true' if k&1 else 'false'}
    for suffix in ['h','a','u']:
        assert defs['|m_isa_contract_'+suffix+'|'][4]=='true'
    def expand(x):
        if not isinstance(x,tuple):return x
        if isinstance(x[0],str) and x[0] in leaves:
            assert x[1:]==('state',);return leaves[x[0]]
        if isinstance(x[0],str) and x[0] in defs:
            assert x[1:]==('state',)
            definition=defs[x[0]];assert definition[2]==(('state','|m_isa_contract_s|'),)
            return expand(definition[4])
        assert not (isinstance(x[0],str) and x[0].startswith('|m_isa_contract'))
        return tuple(expand(v) for v in x)
    def emit(x):return '('+' '.join(emit(v) for v in x)+')' if isinstance(x,tuple) else x
    return emit(expand(port('result')))


def query(model,k,premise=False,negative=False):
    actual=instantiate(model,k)
    expected=concrete(k,'A','B')
    if negative:expected=op('bvadd',expected,bv(1,32))
    text='(set-logic QF_BV)\n(set-option :timeout 60000)\n'
    text+='(declare-const A (_ BitVec 32))\n(declare-const B (_ BitVec 32))\n'
    if not premise:text+='(assert (not '+eq(actual,expected)+'))\n'
    return text+'(check-sat)\n'


def main():
    subprocess.run([sys.executable,str(Path(__file__).with_name('m_isa_boundary_audit.py'))],cwd=ROOT,check=True)
    report_path=BOUNDARY/'results.json';report=json.loads(report_path.read_text())
    row=next(x for x in report['checks'] if x['name']=='mul_prove')
    model_path=BOUNDARY/'mul_prove/model/design_smt2.smt2'
    assert row['status']=='PASS' and sha(model_path)==row['model_sha256']
    model=model_path.read_text();OUT.mkdir(parents=True,exist_ok=True);checks=[]
    for k in range(8):
        for suffix in ['', '_premise','_negative']:
            name=f'contract{k}'+suffix
            text=query(model,k,premise=suffix=='_premise',negative=suffix=='_negative')
            cfg=OUT/(name+'.smt2');cfg.write_text(text)
            run=subprocess.run([TOOLS/'z3',cfg],capture_output=True,text=True,timeout=75)
            log=cfg.with_suffix('.log');log.write_text(run.stdout+run.stderr)
            expected='sat' if suffix else 'unsat'
            assert run.returncode==0 and run.stdout.strip()==expected and not run.stderr,(name,run.stdout,run.stderr)
            checks.append(dict(name=name,status=expected,input_sha256=sha(cfg),log_sha256=sha(log)))
        print('M_CONTRACT_BIND',k,'PASS',flush=True)
    result=dict(status='PASS_EXACT_CONTRACT',queries=checks,
        sources={str(p):sha(p) for p in [report_path,model_path,Path(__file__),Path(__file__).with_name('m_isa_boundary_audit.py')]},
        formulas=[concrete(k,'a','b') for k in range(8)],
        instantiation='Recursive expansion of exact pure SMT definitions, with checked primary-input widths and constant opcode substitution; no output assumptions.',
        proved='The concrete Booth/SRT result formulas after the eight proven core operation selections equal the exact m_isa_contract result for every input pair. No arithmetic assertion is assumed in these bridge queries.',
        full_core_m_closed=False)
    (OUT/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print('M_CONTRACT_BIND_PASS instructions=8 negatives=8')

if __name__=='__main__':main()
