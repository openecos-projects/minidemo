#!/usr/bin/env python3
"""Check an exact polynomial certificate for the actual Booth row sum.

The actual SMT bridges discharge each word-level premise. A BV64 value is
represented by its integer residue modulo 2^64; add/mul/constant-shift then
induce the equations below with unrestricted integer carry witnesses.
This theorem ends at the row sum, before the sequential Wallace datapath.
"""
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from booth_rows import ROOT,OUT as ROWS,Z3,sha,targets

OUT=ROOT/'build/rv32_core/formal_booth_product'
MOD=1<<64


def clean(p):return Counter({m:c for m,c in p.items() if c})
def var(n):return Counter({(n,):1})
def constant(k):return Counter({():k})


def plus(*ps):
    result=Counter()
    for p in ps:result.update(p)
    return clean(result)


def scale(k,p):return clean(Counter({m:k*c for m,c in p.items()}))
def minus(a,b):return plus(a,scale(-1,b))


def times(a,b):
    result=Counter()
    for ma,ca in a.items():
        for mb,cb in b.items():result[tuple(sorted(ma+mb))]+=ca*cb
    return clean(result)


def certificate():
    a,b,p=map(var,['A','B','P'])
    rows=[var(f'R{k}') for k in range(18)]
    fixes=[var(f'F{k}') for k in range(17)]
    weights=[var(f'W{k}') for k in range(17)]
    expected=[var(f'E{k}') for k in range(17)]
    digits=[var(f'D{k}') for k in range(17)]
    # Each equation is zero. T denotes an unrestricted integer multiple of
    # MOD, not a hardware register, and does not constrain any input value.
    relations={
        'sum':minus(minus(p,plus(*rows)),scale(MOD,var('Tsum'))),
        'correction':minus(minus(rows[17],plus(*fixes)),scale(MOD,var('Tcorr'))),
        'recode':minus(minus(b,plus(*(scale(4**k,digits[k]) for k in range(17)))),scale(MOD,var('Tbits'))),
    }
    multipliers={'sum':constant(1),'correction':constant(1),'recode':scale(-1,a)}
    carry=plus(var('Tsum'),var('Tcorr'),scale(-1,times(a,var('Tbits'))))
    for k in range(17):
        relations[f'row{k}']=minus(minus(plus(rows[k],fixes[k]),weights[k]),scale(MOD,var(f'Trow{k}')))
        relations[f'weight{k}']=minus(minus(weights[k],scale(4**k,expected[k])),scale(MOD,var(f'Tweight{k}')))
        relations[f'digit{k}']=minus(minus(expected[k],times(a,digits[k])),scale(MOD,var(f'Tdigit{k}')))
        multipliers[f'row{k}']=constant(1)
        multipliers[f'weight{k}']=constant(1)
        multipliers[f'digit{k}']=constant(4**k)
        carry=plus(carry,var(f'Trow{k}'),var(f'Tweight{k}'),scale(4**k,var(f'Tdigit{k}')))
    conclusion=minus(minus(p,times(a,b)),scale(MOD,carry))
    return relations,multipliers,conclusion


def check(relations,multipliers,conclusion):
    assert set(relations)==set(multipliers)
    derived=plus(*(times(multipliers[n],relation) for n,relation in relations.items()))
    assert derived==conclusion,minus(derived,conclusion)


def serial(p):return [{'variables':list(m),'coefficient':c} for m,c in sorted(p.items())]


def residue_formula(negative=False):
    modulus=MOD+1 if negative else MOD
    # Here T can be any integer, including the mathematical A*B. Substituting
    # it does not add a multiplication assumption to the RTL.
    return f'''(set-logic QF_LIA)
(set-option :timeout 30000)
(declare-const P Int)(declare-const T Int)(declare-const Q Int)
(assert (and (<= 0 P) (< P {MOD}) (= (- P T) (* {modulus} Q))))
(assert (not (= P (mod T {MOD}))))
(check-sat)
'''


def main():
    subprocess.run([sys.executable,str(Path(__file__).with_name('booth_rows_audit.py'))],cwd=ROOT,check=True)
    accepted=ROOT/'build/rv32_core/booth_rows_acceptance.json'
    audit=json.loads(accepted.read_text());assert audit['status']=='PASS' and audit['data_assumptions']==0
    report=json.loads((ROWS/'results.json').read_text())
    assert audit['report_sha256']==sha(ROWS/'results.json')
    assert [r['name'] for r in report['bridge'][:4]]==list(targets())
    assert all(r['status']=='unsat' for r in report['bridge'][:4])
    relations,multipliers,conclusion=certificate();check(relations,multipliers,conclusion)
    rejected=[]
    for name in ['correction','recode','digit8','weight16','row0']:
        corrupted=dict(multipliers);corrupted[name]=scale(2,corrupted[name])
        try:check(relations,corrupted,conclusion)
        except AssertionError:rejected.append(name)
        else:raise AssertionError('accepted corrupted algebra certificate: '+name)
    OUT.mkdir(parents=True,exist_ok=True)
    algebra=dict(modulus=MOD,relations={k:serial(p) for k,p in relations.items()},
                 multipliers={k:serial(p) for k,p in multipliers.items()},conclusion=serial(conclusion))
    cert=OUT/'certificate.json';cert.write_text(json.dumps(algebra,indent=2)+'\n')
    residues=[]
    for name,negative in [('residue_unique',False),('negative_modulus',True)]:
        cfg=OUT/(name+'.smt2');cfg.write_text(residue_formula(negative))
        run=subprocess.run([Z3,cfg],capture_output=True,text=True,timeout=40)
        log=OUT/(name+'.log');log.write_text(run.stdout+run.stderr)
        expected='sat' if negative else 'unsat'
        assert run.returncode==0 and run.stdout.strip()==expected and not run.stderr
        residues.append(dict(name=name,status=expected,input_sha256=sha(cfg),log_sha256=sha(log)))
    result=dict(status='PASS_ROW_PRODUCT',validator_sha256=sha(Path(__file__)),
                actual_rtl_bridge_report_sha256=sha(accepted),certificate_sha256=sha(cert),
                relation_count=len(relations),coefficient_negative_controls=rejected,residue_checks=residues,
                proved='For every actual multiplier operand/sign state, the modulo-2^64 sum of the eighteen actual Booth rows equals the modulo-2^64 product of the corresponding two sign/zero-extended operands.',
                premise_mapping={
                    'sum':'P is the defined sum of actual rows modulo 2^64; it is not the sequential multiplier result.',
                    'row*':'row_links: actual row plus actual fix equals actual weighted expected word.',
                    'correction':'row_links: actual row17 equals the final correction prefix; the prefix starts at zero and adds every fix.',
                    'weight*':'row_links: actual weighted word is the expected word shifted left by 2*k (BV64 multiplication by 4^k).',
                    'digit*':'digit_products: all eight codes exhaust the 3-bit code; actual expected word is BV64 A*D for its actual digit.',
                    'recode':'recode_sum: the actual digit words shifted by 2*k sum to actual extended B in BV64.',
                    'operand_interpretation':'operand_extension: actual A/B use the actual latched input words and sign controls.',
                },
                semantic_basis='SMT-LIB BV64 add/mul/constant-shift are integer residue arithmetic modulo 2^64. The certificate uses no division of modular equations and no cancellation of a nonunit.',
                full_core_m_closed=False,pending='Connect this row-sum theorem through actual registered compression and retirement; complete the corresponding SRT result certificate.')
    (OUT/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print('BOOTH_ROW_PRODUCT_PASS actual_RTL_bridges=4 algebra_relations=54 negative_controls=6')


if __name__=='__main__':main()
