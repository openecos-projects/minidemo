#!/usr/bin/env python3
"""Compose the actual SRT transaction bridges into a total division theorem.

The small polynomial kernel checks integer induction certificates. Exact SMT
queries in srt_transaction.py bind their variables to the proved RTL states,
including wide equalities that rule out modular overflow. Quotient uniqueness
then determines the 32-bit magnitude results; signed restoration is the
actual SIGN transition, including modular INT_MIN/-1 behavior.
"""
import json
from pathlib import Path
import subprocess
import sys
from srt_transaction import ROOT,OUT as BRIDGES,sha,Z3,branches
from booth_product import var,constant,plus,minus,scale,times,check,serial

OUT=ROOT/'build/rv32_core/formal_srt_result'


def certificates():
    q,s,d,k,qn,sn,c=map(var,['Q','S','D','digit','Qnext','Snext','c'])
    base={'q':minus(q,c),'s':minus(s,times(c,d))}
    step={'old':minus(s,times(q,d)),
          'q':minus(qn,plus(scale(4,q),k)),
          's':minus(sn,plus(scale(4,s),times(k,d)))}
    return [dict(name='base',relations=base,weights={'q':scale(-1,d),'s':constant(1)},conclusion=minus(s,times(q,d))),
            dict(name='induction',relations=step,weights={'old':constant(4),'q':scale(-1,d),'s':constant(1)},
                 conclusion=minus(sn,times(qn,d)))]


def unsigned_formula(negative=False):
    # A/B are unsigned 32-bit magnitudes, T=2**shift>0, and R/Q are
    # signed ghost/partial integers. q is only a residue of Q-c here;
    # equality q=Q-c is a conclusion, never a circular premise.
    corrected='(+ Q c)' if negative else '(- Q c)'
    return f'''(set-logic QF_NIA)
(set-option :timeout 60000)
(declare-const A Int)(declare-const B Int)(declare-const T Int)
(declare-const Q Int)(declare-const R Int)(declare-const c Int)
(declare-const Qc Int)(declare-const Rc Int)(declare-const q Int)(declare-const r Int)
(assert (and (<= 0 A) (<= A 4294967295) (<= 1 B) (<= B 4294967295) (> T 0)
             (= c (ite (< R 0) 1 0))
             (= (* A T) (+ (* Q (* B T)) R))
             (= Qc {corrected}) (= Rc (+ R (* c (* B T))))
             (= Rc (* r T)) (<= 0 Rc) (< Rc (* B T))
             (= q (mod Qc 4294967296))))
(assert (not (and (= A (+ (* q B) r)) (= q (- Q c))
                  (<= 0 q) (<= q 4294967295) (<= 0 r) (< r B))))
(check-sat)
'''+('(get-value (A B T Q R c Qc Rc q r))\n' if negative else '')


def unique_formula():
    return '''(set-logic QF_NIA)
(set-option :timeout 60000)
(declare-const A Int)(declare-const B Int)(declare-const q Int)(declare-const r Int)
(assert (and (<= 0 A) (<= A 4294967295) (<= 1 B) (<= B 4294967295)
             (<= 0 q) (<= q 4294967295) (<= 0 r) (< r B) (= A (+ (* q B) r))))
(assert (not (and (= q (div A B)) (= r (mod A B)))))
(check-sat)
'''


def short_formula():
    return '''(set-logic QF_NIA)
(set-option :timeout 60000)
(declare-const A Int)(declare-const B Int)
(assert (and (<= 0 A) (< A B) (<= B 4294967295)))
(assert (not (and (= (div A B) 0) (= (mod A B) A))))
(check-sat)
'''


def main():
    subprocess.run([sys.executable,str(Path(__file__).with_name('srt_transaction.py'))],cwd=ROOT,check=True)
    report_path=BRIDGES/'results.json';report=json.loads(report_path.read_text())
    assert report['status']=='PASS_ACTUAL_SRT_BRIDGES'
    assert [x['name'] for x in report['queries']]==[
        n+suffix for n in branches() for suffix in ['', '_premise']]+['negative_result']
    assert [x['status'] for x in report['queries']]==['unsat','sat']*len(branches())+['sat']
    OUT.mkdir(parents=True,exist_ok=True)
    certs=certificates();serialized=[]
    for c in certs:
        check(c['relations'],c['weights'],c['conclusion'])
        broken={**c['weights'],'q':scale(-2,var('D'))}
        try:check(c['relations'],broken,c['conclusion'])
        except AssertionError:pass
        else:raise AssertionError('bad induction coefficient accepted')
        serialized.append(dict(name=c['name'],relations={n:serial(p) for n,p in c['relations'].items()},
                               weights={n:serial(p) for n,p in c['weights'].items()},conclusion=serial(c['conclusion'])))
    checks=[]
    for name,formula in [('unsigned',unsigned_formula()),('unique',unique_formula()),
                         ('short',short_formula()),('negative_correction',unsigned_formula(True))]:
        path=OUT/(name+'.smt2');path.write_text(formula)
        run=subprocess.run([Z3,path],capture_output=True,text=True,timeout=75)
        log=path.with_suffix('.log');log.write_text(run.stdout+run.stderr)
        expected='sat' if name.startswith('negative') else 'unsat'
        assert run.returncode==0 and run.stdout.splitlines()[0]==expected and not run.stderr,(name,run.stdout,run.stderr)
        assert '(error ' not in run.stdout
        if expected=='sat':
            from booth_conservation import parse
            pairs=parse('\n'.join(run.stdout.splitlines()[1:]))
            def integer(v):return -int(v[1]) if isinstance(v,tuple) and v[0]=='-' else int(v)
            v={k:integer(x) for k,x in pairs}
            a,b,t,q,r,c,qc,rc,uq,ur=[v[n] for n in ['A','B','T','Q','R','c','Qc','Rc','q','r']]
            assert 0<=a<=0xffffffff and 1<=b<=0xffffffff and t>0 and c==int(r<0)
            assert a*t==q*b*t+r and qc==q+c and rc==r+c*b*t and rc==ur*t and 0<=rc<b*t
            assert uq==qc%(1<<32) and (a!=uq*b+ur or uq!=q-c or not 0<=uq<=0xffffffff or not 0<=ur<b)
        checks.append(dict(name=name,status=expected,input_sha256=sha(path),log_sha256=sha(log)))
    result=dict(status='PASS_DIVIDER_RESULT',validator_sha256=sha(Path(__file__)),
        dependencies={str(p):sha(p) for p in [report_path,Path(__file__).with_name('srt_transaction.py'),Path(__file__).with_name('booth_product.py')]},
        integer_certificates=serialized,integer_queries=checks,
        signal_interpretation={
            'A/B':'unsigned formal_ma/formal_mb captured from accepted a/b and sign control; preserved until completion',
            'Q/S':'signed formal_q[35:0]/formal_scaled[71:0]',
            'D/R':'unsigned divisor[31:0]/signed partial[35:0]',
            'T':'2**shift, with 0<=shift<=31 by the actual 5-bit port',
            'q/r':'unsigned unsigned_quotient/unsigned_remainder after CORRECT or short NORMALIZE',
        },
        derivation=[
            'accept captures all original operands and sign/remainder controls. b=0 goes directly to DONE with the specified result.',
            'absolute and normalize preserve accepted magnitudes. The short A<B branch supplies q=0,r=A; the short integer query proves its division contract.',
            'initial sets Q=c and S=cD, c in {0,1}; the base certificate proves S=QD.',
            'iterate establishes signed, NON-WRAPPING Qnext=4Q+digit and Snext=4S+digit*D with digit in {-2,-1,0,1,2}; D is stable. The induction certificate proves Snext=Qnext*D.',
            'iterate starts at steps=0 and increments through 15 to CORRECT at 16. Reset cancels from all phases; no other transition can enter CORRECT.',
            'correct establishes D=B*T, processed=A*T, S+R=processed, Rc=R+cD, 0<=Rc<D, Rc=r*T, and q=(Q-c) mod 2**32. All widened equalities fit their widths as exact integers.',
            'unsigned proves A=qB+r, q=Q-c in [0,2**32-1], and r in [0,B). unique proves q=A/B and r=A%B.',
            'sign applies the accepted quotient/remainder sign modulo 2**32 and enters DONE. The result includes the RV32 signed overflow bit pattern. hold/consume/reset/ready_decode cover the complete response lifetime.',
        ],
        proved='For every accepted transaction not canceled by reset, actual rv32_srt4 returns: if b=0, want_remainder?a:0xffffffff; otherwise sign-restored abs(a)/abs(b) or abs(a)%abs(b), with 32-bit modular negation. All operand values, signed/unsigned modes, output stalls and resets are covered.',
        full_core_m_closed=False,pending='Bind the actual arithmetic unit theorems through core transport and the RVFI adapter to the eight instruction contracts.')
    (OUT/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print('SRT_DIVIDER_RESULT_PASS')

if __name__=='__main__':main()
