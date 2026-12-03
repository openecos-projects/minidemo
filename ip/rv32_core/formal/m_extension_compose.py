#!/usr/bin/env python3
"""Check candidate algebraic bridges; not yet an end-to-end RTL certificate."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FORMAL = Path(__file__).resolve().parent
OUT = ROOT / 'build/rv32_core/formal_m_extension'
Z3 = Path(str(formal_bin() / 'z3'))
COMPONENTS = {
    'booth': ROOT / 'build/rv32_core/booth_math_acceptance.json',
    'srt': ROOT / 'build/rv32_core/srt_math_acceptance.json',
    'transport': ROOT / 'build/rv32_core/m_transport_acceptance.json',
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def input_sources():
    names = [
        'ip/rv32_core/rtl/rv32_booth_wallace.sv',
        'ip/rv32_core/rtl/rv32_add64.sv',
        'ip/rv32_core/rtl/rv32_srt4.sv',
        'ip/rv32_core/rtl/rv32_srt_step.sv',
        'ip/rv32_core/rtl/rv32_muldiv.sv',
        'ip/rv32_core/rtl/rv32_core.sv',
        'ip/rv32_core/formal/booth_math.py',
        'ip/rv32_core/formal/booth_math.svh',
        'ip/rv32_core/formal/booth_audit.py',
        'ip/rv32_core/formal/srt_math.py',
        'ip/rv32_core/formal/srt_math.svh',
        'ip/rv32_core/formal/srt_integer_lemmas.json',
        'ip/rv32_core/formal/srt_audit.py',
        'ip/rv32_core/formal/m_transport.py',
        'ip/rv32_core/formal/m_transport.svh',
        'ip/rv32_core/formal/m_transport_audit.py',
        'ip/rv32_core/formal/m_extension_compose.py',
    ]
    return [ROOT / name for name in names]


def assert_actual_contracts():
    booth = (FORMAL / 'booth_math.svh').read_text()
    srt = (FORMAL / 'srt_math.svh').read_text()
    transport = (FORMAL / 'm_transport.svh').read_text()
    booth_rtl = (ROOT / 'ip/rv32_core/rtl/rv32_booth_wallace.sv').read_text()
    required_booth = [
        'assert(subtotal[17]=={{32{sb && operand_b[31]}},operand_b});',
        'assign digits[k]=code==1 || code==2 ? 64\'sd1 : code==3 ? 64\'sd2 :',
        'wire [63:0] expected=code==1 || code==2 ? multiplicand : code==3 ? multiplicand<<1 :',
        'wire [63:0] fixup={63\'b0,negative[k]}<<(2*k);',
        'assert(rows[k]+fixup==(expected<<(2*k)));',
        'assert(rows[17]==correction[17]);',
        'assert(level1[2*k]+level1[2*k+1]==rows[3*k]+rows[3*k+1]+rows[3*k+2]);',
        'assert(level2[2*k]+level2[2*k+1]==level1[3*k]+level1[3*k+1]+level1[3*k+2]);',
        'assert(level3[2*k]+level3[2*k+1]==stage1[3*k]+stage1[3*k+1]+stage1[3*k+2]);',
        'assert(level4[2*k]+level4[2*k+1]==level3[3*k]+level3[3*k+1]+level3[3*k+2]);',
        'assert(level5[0]+level5[1]==level4[0]+level4[1]+level4[2]);',
        'assert(level6[0]+level6[1]==level5[0]+level5[1]+level5[2]);',
        'assert(product==sum_row+carry_row);',
        'assert(result==captured_result);',
        'assert(stage1[k]==captured_stage1[k]);',
        'assert(sum_row==captured_sum);assert(carry_row==captured_carry);',
    ]
    for fragment in required_booth:
        assert booth.count(fragment) == 1, fragment
    assert booth_rtl.count('assign negative[n]=code[2] && code!=7;') == 1
    assert booth_rtl.count('assign rows[17][bitnum]=negative[bitnum/2];') == 1

    required_srt = [
        'formal_q<=formal_q*4+{{33{digit[2]}},digit};',
        'formal_scaled<=formal_scaled*4+formal_digit_product;',
        'assert(formal_scaled+formal_r==$signed({8\'b0,formal_processed}));',
        'assert(formal_steps==16);',
        'assert(formal_processed==(formal_normalized>>(32-formal_steps*2)));',
        'assert(shift==clz32(formal_mb));',
        'assert(formal_mb!=0);',
        'assert(corrected_quotient==formal_q[31:0]-(partial[35] ? 32\'d1 : 32\'d0));',
        'assert(corrected_remainder<divisor_ext);',
        'assert((corrected_remainder&((36\'d1<<shift)-1))==0);',
        'if(formal_rem)formal_result<=formal_sa ? -formal_ur : formal_ur;',
        'else formal_result<=(formal_sa^formal_sb) ? -formal_uq : formal_uq;',
        'if(formal_b==0)assert(result==(formal_rem ? formal_a : 32\'hffffffff));',
        'assert(result==formal_result);',
    ]
    for fragment in required_srt:
        expected_count = 2 if fragment == 'assert(corrected_remainder<divisor_ext);' else 1
        assert srt.count(fragment) == expected_count, fragment

    required_transport = [
        'assert(formal_mul_sa==(x_insn[14:12]==1 || x_insn[14:12]==2));',
        'assert(formal_mul_sb==(x_insn[14:12]==1));',
        'assert(formal_div_signed==!x_insn[12]);assert(formal_div_remainder==x_insn[13]);',
        'assert(formal_mul_a==x_src1 && formal_mul_b==x_src2);',
        'assert(formal_div_a==x_src1 && formal_div_b==x_src2);',
        'assert(md_result==formal_engine_result);',
        'assert(trace_rd_data==(trace_rd==0 ? 32\'b0 : formal_w_result));',
        'assert(trace_mem_rmask==0 && trace_mem_wmask==0);',
    ]
    for fragment in required_transport:
        assert transport.count(fragment) == 1, fragment


def compressor_model():
    mod = 1 << 64
    decl, constraints = [], []

    def var(name):
        decl.append(f'(declare-const {name} Int)')
        constraints.append(f'(and (<= 0 {name}) (< {name} {mod}))')
        return name

    def add(xs):
        return '(+ ' + ' '.join(xs) + ')'

    def modsum(xs):
        return f'(mod {add(xs)} {mod})'

    def comp(out, ins):
        constraints.append(f'(= {modsum(out)} {modsum(ins)})')

    rows = [var(f'r{i}') for i in range(18)]
    l1 = [var(f'l1_{i}') for i in range(12)]
    l2 = [var(f'l2_{i}') for i in range(8)]
    s1 = [var(f's1_{i}') for i in range(8)]
    l3 = [var(f'l3_{i}') for i in range(6)]
    l4 = [var(f'l4_{i}') for i in range(4)]
    l5 = [var(f'l5_{i}') for i in range(3)]
    l6 = [var(f'l6_{i}') for i in range(2)]
    sum_row, carry_row, result = [var(n) for n in ('sum_row', 'carry_row', 'result')]
    for k in range(6):
        comp(l1[2*k:2*k+2], rows[3*k:3*k+3])
    for k in range(4):
        comp(l2[2*k:2*k+2], l1[3*k:3*k+3])
    for i in range(8):
        constraints.append(f'(= {s1[i]} {l2[i]})')
    for k in range(2):
        comp(l3[2*k:2*k+2], s1[3*k:3*k+3])
    constraints.extend([f'(= {l3[4]} {s1[6]})', f'(= {l3[5]} {s1[7]})'])
    for k in range(2):
        comp(l4[2*k:2*k+2], l3[3*k:3*k+3])
    comp(l5[:2], l4[:3])
    constraints.append(f'(= {l5[2]} {l4[3]})')
    comp(l6, l5)
    constraints.extend([
        f'(= {sum_row} {l6[0]})', f'(= {carry_row} {l6[1]})',
        f'(= {result} (mod (+ {sum_row} {carry_row}) {mod}))',
    ])
    formula = ('(set-logic QF_LIA)\n(set-option :timeout 30000)\n' +
               '\n'.join(decl) + '\n(assert (and ' + ' '.join(constraints) + '))\n' +
               f'(assert (not (= {result} (mod {add(rows)} {mod}))))\n(check-sat)\n')
    return formula


def row_model():
    mod = 1 << 64
    decl, constraints = [], []

    def var(name):
        decl.append(f'(declare-const {name} Int)')
        constraints.append(f'(and (<= 0 {name}) (< {name} {mod}))')
        return name

    def add(xs):
        return '(+ ' + ' '.join(xs) + ')'

    rows, fixes, expected = [var(f'r{k}') for k in range(18)], [], []
    for k in range(17):
        f, e = var(f'f{k}'), var(f'e{k}')
        fixes.append(f)
        expected.append(e)
        constraints += [
            f'(or (= {f} 0) (= {f} {4**k}))',
            f'(= (mod (+ {rows[k]} {f}) {mod}) (mod (* {e} {4**k}) {mod}))',
        ]
    constraints.append(f'(= {rows[17]} (mod {add(fixes)} {mod}))')
    weighted = add([f'(* {e} {4**k})' for k, e in enumerate(expected)])
    formula = ('(set-logic QF_LIA)\n(set-option :timeout 30000)\n' +
               '\n'.join(decl) + '\n(assert (and ' + ' '.join(constraints) + '))\n' +
               f'(assert (not (= (mod {add(rows)} {mod}) (mod {weighted} {mod}))))\n(check-sat)\n')
    return formula


def recoding_model():
    bits = [f'b{i}' for i in range(32)]
    sign = 'sgn'
    decl = '\n'.join(f'(declare-const {x} Int)' for x in [*bits, sign])
    constraints = [f'(and (<= 0 {x}) (<= {x} 1))' for x in [*bits, sign]]
    constraints.append(f'(<= {sign} b31)')

    def bit(i):
        if i == -1:
            return '0'
        return bits[i] if i < 32 else sign

    digits = [f'(+ {bit(2*k-1)} {bit(2*k)} (* (- 2) {bit(2*k+1)}))' for k in range(17)]
    lhs = '(+ ' + ' '.join(f'(* {4**k} {d})' for k, d in enumerate(digits)) + ')'
    rhs = '(+ ' + ' '.join(f'(* {2**i} {bits[i]})' for i in range(32)) + f' (* (- 1) {sign} {2**32})' + ')'
    return ('(set-logic QF_LIA)\n(set-option :timeout 30000)\n' + decl +
            '\n(assert (and ' + ' '.join(constraints) + f'))\n(assert (not (= {lhs} {rhs})))\n(check-sat)\n')


def row_digit_model(code):
    b0, b1, b2 = code & 1, (code >> 1) & 1, (code >> 2) & 1
    digit = b0 + b1 - 2*b2
    rtl_digit = {0: 0, 1: 1, 2: 1, 3: 2, 4: -2, 5: -1, 6: -1, 7: 0}[code]
    expected = {0: '0', 1: 'A', 2: '(* 2 A)', -1: '(- A)', -2: '(- (* 2 A))'}[digit]
    return (f'(set-logic QF_LIA)\n(declare-const A Int)\n(declare-const E Int)\n'
            f'(assert (= E {expected}))\n'
            f'(assert (not (and (= {rtl_digit} {digit}) (= E (* {rtl_digit} A)))))\n'
            f'(check-sat)\n')


def product_model():
    mod = 1 << 64
    digits = [f'd{i}' for i in range(17)]
    products = [f'e{i}' for i in range(17)]
    decl = '\n'.join(f'(declare-const {n} Int)' for n in ['A', 'B', *digits, *products])
    constraints = []
    for d, e in zip(digits, products):
        constraints.extend([f'(<= (- 2) {d})', f'(<= {d} 2)', f'(= {e} (* {d} A))'])
    constraints.append('(= B (+ ' + ' '.join(f'(* {4**k} {d})' for k, d in enumerate(digits)) + '))')
    weighted = '(+ ' + ' '.join(f'(* {4**k} {e})' for k, e in enumerate(products)) + ')'
    return ('(set-logic QF_NIA)\n(set-option :timeout 30000)\n' + decl +
            '\n(assert (and ' + ' '.join(constraints) + f'))\n(assert (not (= (mod {weighted} {mod}) (mod (* A B) {mod}))))\n(check-sat)\n')


def srt_unsigned_model():
    return '''(set-logic QF_NIA)
(set-option :timeout 30000)
(declare-const A Int)(declare-const B Int)(declare-const T Int)
(declare-const Q Int)(declare-const R Int)(declare-const c Int)
(declare-const Qc Int)(declare-const Rc Int)(declare-const q Int)(declare-const r Int)
(assert (and (<= 0 A) (<= A 4294967295) (<= 1 B) (<= B 4294967295) (> T 0)
             (<= 0 c) (<= c 1) (= c (ite (< R 0) 1 0))
             (= (* A T) (+ (* Q (* B T)) R))
             (= Qc (- Q c)) (= Rc (+ R (* c (* B T))))
             (= Rc (* r T)) (<= 0 Rc) (< Rc (* B T))
             (= q (mod Qc 4294967296))))
(assert (not (and (= A (+ (* q B) r)) (= q Qc)
                  (<= 0 Qc) (<= Qc 4294967295) (<= 0 r) (< r B))))
(check-sat)
'''


def quotient_unique_model():
    return '''(set-logic QF_NIA)
(set-option :timeout 30000)
(declare-const A Int)(declare-const B Int)(declare-const q Int)(declare-const r Int)
(assert (and (<= 0 A) (<= A 4294967295) (> B 0) (<= B 4294967295)
             (<= 0 q) (<= q 4294967295) (<= 0 r) (< r B) (= A (+ (* q B) r))))
(assert (not (and (= q (div A B)) (= r (mod A B)))))(check-sat)
'''


def srt_denormalize_model():
    return '''(set-logic QF_BV)
(set-option :timeout 30000)
(declare-const x (_ BitVec 36))
(declare-const sh (_ BitVec 6))
(define-fun sh36 () (_ BitVec 36) ((_ zero_extend 30) sh))
(define-fun factor () (_ BitVec 36) (bvshl #b000000000000000000000000000000000001 sh36))
(define-fun mask () (_ BitVec 36) (bvsub factor #b000000000000000000000000000000000001))
(define-fun q () (_ BitVec 36) (bvlshr x sh36))
(assert (bvule sh #b011111))
(assert (= (bvand x mask) #b000000000000000000000000000000000000))
(assert (not (= (bvshl q sh36) x)))
(check-sat)
'''


def signed_restore_model():
    return '''(set-logic QF_NIA)
(set-option :timeout 30000)
(declare-const A Int)(declare-const B Int)(declare-const Q Int)(declare-const R Int)
(declare-const sa Int)(declare-const sb Int)(declare-const x Int)(declare-const y Int)
(declare-const qs Int)(declare-const rs Int)
(assert (and (<= 0 A) (<= A 2147483648) (<= 1 B) (<= B 2147483648)
             (<= 0 Q) (<= Q 2147483648) (<= 0 R) (< R B)
             (= A (+ (* Q B) R))
             (or (= sa 0) (= sa 1)) (or (= sb 0) (= sb 1))
             (= x (ite (= sa 1) (- A) A)) (= y (ite (= sb 1) (- B) B))
             (= qs (ite (= sa sb) Q (- Q)))
             (= rs (ite (= sa 1) (- R) R))))
(assert (not (and (= x (+ (* qs y) rs)) (< (- B) rs) (< rs B)
                  (or (= R 0) (and (= sa 1) (< rs 0)) (and (= sa 0) (> rs 0))))))
(check-sat)
'''


def mul_selector_model():
    return '''(set-logic QF_NIA)
(set-option :timeout 30000)
(declare-const a Int)(declare-const b Int)(declare-const op Int)
(assert (and (<= 0 a) (<= a 4294967295) (<= 0 b) (<= b 4294967295) (<= 0 op) (<= op 3)))
(define-fun sa () Bool (or (= op 1) (= op 2)))
(define-fun sb () Bool (= op 1))
(define-fun A () Int (ite (and sa (>= a 2147483648)) (- a 4294967296) a))
(define-fun B () Int (ite (and sb (>= b 2147483648)) (- b 4294967296) b))
(define-fun p () Int (mod (* A B) 18446744073709551616))
(define-fun actual () Int (ite (= op 0) (mod p 4294967296) (div p 4294967296)))
(define-fun sA () Int (ite (>= a 2147483648) (- a 4294967296) a))
(define-fun sB () Int (ite (>= b 2147483648) (- b 4294967296) b))
(define-fun ref0 () Int (mod (* a b) 4294967296))
(define-fun ref1 () Int (div (mod (* sA sB) 18446744073709551616) 4294967296))
(define-fun ref2 () Int (div (mod (* sA b) 18446744073709551616) 4294967296))
(define-fun ref3 () Int (div (* a b) 4294967296))
(define-fun expected () Int (ite (= op 0) ref0 (ite (= op 1) ref1 (ite (= op 2) ref2 ref3))))
(assert (not (= actual expected)))(check-sat)
'''


def div_control_model():
    return '''(set-logic QF_BV)
(declare-const op (_ BitVec 3))
(assert (and (bvuge op #b100) (bvule op #b111)))
(define-fun actual_signed () Bool (= ((_ extract 0 0) op) #b0))
(define-fun actual_rem () Bool (= ((_ extract 1 1) op) #b1))
(define-fun table_signed () Bool (or (= op #b100) (= op #b110)))
(define-fun table_rem () Bool (or (= op #b110) (= op #b111)))
(assert (or (not (= actual_signed table_signed)) (not (= actual_rem table_rem))))
(check-sat)
'''


def negative_row_model():
    original=row_digit_model(4)
    before='(assert (= E (- (* 2 A))))'
    assert original.count(before)==1
    return original.replace(before,'(assert (= E (* 2 A)))')


MODELS = {
    'compressor_conservation': (compressor_model, 'unsat'),
    'row_correction_telescope': (row_model, 'unsat'),
    'radix4_recoding_integer': (recoding_model, 'unsat'),
    **{f'row_digit_{code}': (lambda code=code: row_digit_model(code), 'unsat') for code in range(8)},
    'booth_product_identity': (product_model, 'unsat'),
    'srt_unsigned_contract': (srt_unsigned_model, 'unsat'),
    'srt_quotient_unique': (quotient_unique_model, 'unsat'),
    'srt_denormalize': (srt_denormalize_model, 'unsat'),
    'srt_signed_restore': (signed_restore_model, 'unsat'),
    'mul_decode_selector': (mul_selector_model, 'unsat'),
    'div_control_decode': (div_control_model, 'unsat'),
    'negative_row_table': (negative_row_model, 'sat'),
}


def run_models():
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    for name, (builder, expected) in MODELS.items():
        model = OUT / f'{name}.smt2'
        model.write_text(builder())
        run = subprocess.run([str(Z3), str(model)], capture_output=True, text=True, timeout=180)
        log = run.stdout + run.stderr
        (OUT / f'{name}.log').write_text(log)
        status = run.stdout.splitlines()[0] if run.stdout.splitlines() else 'NO_STATUS'
        row = dict(name=name, expected=expected, status=status, returncode=run.returncode,
                   model_sha256=sha(model), log_sha256=sha(OUT / f'{name}.log'))
        assert run.returncode == 0 and status == expected and '(error ' not in log, (name, log)
        # Check the hypotheses alone are satisfiable. An inconsistent premise
        # must never be accepted as a useful bridge merely because its theorem
        # query is unsat. The final assert in each builder is the negated goal.
        formula=builder()
        cut=formula.rfind('(assert ')
        assert cut>=0 and formula[cut:].count('(check-sat)')==1
        premise=OUT/f'{name}_premise.smt2'
        premise.write_text(formula[:cut]+'(check-sat)\n')
        run_p=subprocess.run([str(Z3),str(premise)],capture_output=True,text=True,timeout=180)
        premise_log=OUT/f'{name}_premise.log';premise_log.write_text(run_p.stdout+run_p.stderr)
        assert run_p.returncode==0 and run_p.stdout.strip()=='sat' and not run_p.stderr,(name,run_p.stdout,run_p.stderr)
        row.update(premise_status='sat',premise_sha256=sha(premise),premise_log_sha256=sha(premise_log))
        results.append(row)
        print('M_EXTENSION_COMPOSE', name, status, flush=True)
    return results


def main():
    assert_actual_contracts()
    for validator in ('booth_audit.py', 'srt_audit.py', 'm_transport_audit.py'):
        subprocess.run([sys.executable, str(FORMAL / validator)], cwd=ROOT, check=True)
    components = {name: json.loads(path.read_text()) for name, path in COMPONENTS.items()}
    assert components['booth']['status'] == 'PASS'
    assert components['srt']['status'] == 'PASS'
    assert components['transport']['status'] == 'PASS'
    assert components['transport']['assertions'] == 69
    assert components['transport']['assumptions'] == 2
    assert components['transport']['no_arithmetic_cutpoints'] is True
    hashes = {str(path): sha(path) for path in input_sources()}
    results = run_models()
    assert hashes == {str(path): sha(path) for path in input_sources()}
    report = {
        'status': 'LEMMAS_PASS',
        'full_core_m_closed': False,
        'sources': hashes,
        'component_reports': {name: {'path': str(path), 'sha256': sha(path),
                                      'status': components[name]['status']}
                             for name, path in COMPONENTS.items()},
        'models': results,
        'candidate_derivation': [
            'Booth actual RTL: recoding, 17 corrected partial rows, all 16 compressor groups, final adder, and transaction transfer are independently k-inductive PASS.',
            'Compressor contract model proves the complete registered 3:2 tree preserves the modulo-2^64 sum of all 18 input rows.',
            'Row contract model proves the actual correction-row contract telescopes to the weighted sum of the 17 expected Booth rows modulo 2^64.',
            'Z3 proves the 3-bit Booth digit table and radix-4 recoding identity; Z3 proves the weighted partial-product sum equals the 64-bit product.',
            'SRT actual RTL state/normalization/correction properties and seven integer lemmas are independently audited; the added integer contract proves quotient/remainder identity, range, uniqueness, and sign restoration.',
            'Actual full-core M transport proof connects all eight instruction decodes, unit controls/operands, selected result, writeback, and architectural trace without arithmetic cutpoints.',
            'Opcode/control lemmas describe the intended connection to instruction semantics; this connection still requires a complete certificate against actual RTL and the RVFI boundary.',
        ],
        'flat_rvfi_note': 'The eight stock full-core M arithmetic BMC tasks remain TIMEOUT. These algebraic lemmas do not discharge those obligations.',
        'scope': 'Candidate integer and bitvector algebraic lemmas with separately audited RTL components. Source-fragment matching is a sanity check, not a complete semantic binding certificate.',
        'pending': [
            'Machine-check all RTL-to-integer translations and every premise edge, including widths and modular/signed interpretation.',
            'Compose transactions across sequential Booth stages and SRT shortcuts/correction/sign states without assuming the target result.',
            'Connect actual engine result contracts through the full-core transport and exact RVFI observations.',
        ],
    }
    (OUT / 'results.json').write_text(json.dumps(report, indent=2) + '\n')
    print('M_EXTENSION_ALGEBRA_LEMMAS_PASS models=', len(results), 'full_core_m_closed=False', flush=True)


if __name__ == '__main__':
    main()
