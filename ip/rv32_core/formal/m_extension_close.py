#!/usr/bin/env python3
"""Close all eight actual-core M obligations using a checked proof dependency DAG.

No timed-out stock BMC job is relabeled. This is a separate compositional,
unbounded proof: actual unit arithmetic, actual core induction, concrete
contract instantiation, instruction-spec equality and unchanged checker use.
"""
import json
from pathlib import Path
import subprocess
import sys
from m_isa_boundary import ROOT,NAMES,sha
from m_retirement import local_contract

FORMAL=Path(__file__).resolve().parent
OUT=ROOT/'build/rv32_core'
NODES={
    'booth':('booth_transaction.py','formal_booth_transaction/results.json','PASS_MULTIPLIER_RESULT'),
    'srt':('srt_result.py','formal_srt_result/results.json','PASS_DIVIDER_RESULT'),
    'retirement':('m_retirement.py','formal_m_retirement/results.json','PASS_CONDITIONAL_RETIREMENT'),
    'contract':('m_contract_bind.py','formal_m_contract_bind/results.json','PASS_EXACT_CONTRACT'),
    'checker':('m_stock_boundary.py','formal_m_stock_boundary/results.json','PASS_STOCK_CHECKER_BOUNDARY'),
}


def main():
    reports={};data={}
    for name,(validator,relative,status) in NODES.items():
        subprocess.run([sys.executable,str(FORMAL/validator)],cwd=ROOT,check=True)
        path=OUT/relative;node=json.loads(path.read_text());assert node['status']==status
        reports[str(path)]=sha(path);data[name]=node
    assert len(data['booth']['cycle_equations'])==18
    assert len(data['srt']['integer_certificates'])==2
    assert [(r['name'],r['status']) for r in data['srt']['integer_queries']]==[
        ('unsigned','unsat'),('unique','unsat'),('short','unsat'),('negative_correction','sat')]
    core={r['name']:r['status'] for r in data['retirement']['queries']}
    expected={'base':'unsat','base_premise':'sat','step':'unsat','step_premise':'sat',
              'negative_retire':'sat','negative_missing_contract':'sat'}
    expected.update({f'{task}{k}'+suffix:('sat' if suffix else 'unsat')
                     for k in range(8) for task in ['unit','retire'] for suffix in ['', '_premise']})
    assert core==expected
    assert len(data['contract']['queries'])==24
    assert [(r['name'],r['status']) for r in data['checker']['checks']]==[(n,'PASS') for n in NAMES]+[('negative_result','NEGATIVE_REJECTED')]
    base=OUT/'rvfi_formal';jobs=base/'cores/ecos/checks'
    checker=base/'checks/rvfi_insn_check.sv'
    assert data['checker']['sources'][str(checker)]==sha(checker)
    stock_configs={};stock_models={}
    for name in NAMES:
        cfg=jobs/f'insn_{name}_ch0.sby';text=cfg.read_text()
        assert '`define RISCV_FORMAL_INSN_MODEL rvfi_insn_'+name+'\n' in text
        assert 'ALTOPS' not in text and 'RISCV_FORMAL_PMA_MAP' not in text and 'RISCV_FORMAL_VALIDADDR' not in text
        stock_configs['insn_'+name+'_ch0']=sha(cfg)
        model=base/'insns'/f'insn_{name}.v';accepted=OUT/'rvfi/models'/f'insn_{name}.v'
        assert sha(model)==sha(accepted)
        stock_models[name]=sha(model)
    source_files=[*sorted((ROOT/'ip/rv32_core/rtl').glob('*.sv')),
                  *sorted(FORMAL.glob('*.py')),*sorted(FORMAL.glob('*.svh')),FORMAL/'m_isa_contract.sv',
                  ROOT/'ip/rv32_core/rvfi/rv32_rvfi.sv',ROOT/'ip/rv32_core/rvfi/formal_wrapper.sv',
                  checker,base/'checks/rvfi_macros.vh']
    result=dict(status='PASS_M_EXTENSION',full_core_m_closed=True,
        instructions=NAMES,stock_configs=stock_configs,stock_models=stock_models,
        sources={str(p):sha(p) for p in source_files},reports=reports,
        validator_sha256=sha(Path(__file__)),
        discharged_local_premise=local_contract(),
        proof_dependencies=[
            'Actual Booth row SMT lemmas + exact modular polynomial certificate + time-indexed compressor sums + real state transitions => multiplier result.',
            'Actual SRT sequence invariants + wide transition equalities + checked integer induction/correction/uniqueness => divider result.',
            'Actual full-core transport induction and eight unit binding queries map accepted operands, signedness, opcode and ready/result to those unit theorems. This discharges the sole local arithmetic premise.',
            'Actual-core base/step induction with an arbitrary pure ISA function carries the discharged unit result through MEM/WB to actual RVFI. x0 source values, fetch-fault packets, destination, PC and memory masks are included.',
            'Exact concrete-contract SMT instantiations specialize ISA to the mathematical Booth/SRT results for all eight opcodes.',
            'Eight independent no-assumption instruction-boundary proofs equate that contract to the pinned RVFI specs. Exact SMT bridges establish the original checker consumes the same operands and tuple; all its assertions follow.',
        ],
        proof_method='COMPOSITIONAL_UNBOUNDED',functional_rtl_changes=False,unproved_arithmetic_premises=[],
        assumptions=['Initial synchronous reset','Single-clock sampling convention','Legal one-outstanding native bus handshake; response values, errors, waits, interrupts and later resets remain arbitrary'],
        scope='All eight M instruction result/checker obligations for the current core and RVFI configuration. Unit result theorems include all operands, zero division, signed overflow, backpressure and reset cancellation. Unbounded safety proof; no fairness/liveness assumption on external memory.',
        stock_bmc='Direct whole-core BMC records, when present, keep their actual status and source revision. The independently checked compositional certificate supplies the accepted instruction proof for the current core.',
        outside_scope=['CSR retirement (audited separately by rvfi/csr_audit.py)','whole privileged-ISA certification','all-instruction whole-core induction','physical implementation/signoff'])
    path=OUT/'m_extension_acceptance.json';path.write_text(json.dumps(result,indent=2)+'\n')
    print('M_EXTENSION_ACCEPTANCE_PASS instructions=8 unproved_arithmetic_premises=0 full_core_m_closed=True')

if __name__=='__main__':main()
