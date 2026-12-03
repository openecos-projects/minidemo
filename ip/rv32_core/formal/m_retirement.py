#!/usr/bin/env python3
"""Inductively compose discharged arithmetic contracts through the actual core.

ISA is an uninterpreted pure function in the *proof schema*, not a substitute
engine in the RTL. Its local ready/result premise is discharged by the actual
Booth and SRT result theorems plus m_transport's operand/control assertions.
Every transition and RVFI signal below comes from the untouched core SMT.
"""
import json
from pathlib import Path
import subprocess
import sys
from m_transport import ROOT,OUT as TRANSPORT,TOOLS,sha
from srt_transaction import bv,eq,op,both,neg,ite,lo

OUT=ROOT/'build/rv32_core/formal_m_retirement'
Z3=TOOLS/'z3'
CORE='wrapper.u_core.u_core.'

def n(name,s='s'):return f'(|transport_top_n {name}| {s})'
def c(name,s='s'):return n(CORE+name,s)
def isa(a,b,operation):return op('ISA',a,b,operation)
def slice_(x,hi,low):return f'((_ extract {hi} {low}) {x})'
def operation(insn):return slice_(insn,14,12)
def is_m(insn):return both([eq(slice_(insn,31,25),bv(1,7)),eq(lo(insn,7),bv(0x33,7))])
def imp(a,b):return op('=>',a,b)


def invariant(s):
    result=[]
    for p in ['m','w']:
        expected=isa(c(f'formal_{p}_a',s),c(f'formal_{p}_b',s),operation(c(f'formal_{p}_insn',s)))
        result.append(imp(c(f'formal_{p}_valid',s),eq(c(f'formal_{p}_result',s),expected)))
    # M has no execution exception. Instruction-access-fault packets are
    # represented as insn=0 by the actual RVFI adapter, never as retired M.
    result.append(imp(both([c('m_valid',s),is_m(c('m_raw',s))]),both([
        neg(c('m_load',s)),neg(c('m_store',s)),imp(c('m_trap',s),eq(c('m_cause',s),bv(1,32)))])))
    result.append(imp(both([c('trace_valid',s),neg(c('trace_interrupt',s)),is_m(c('trace_insn',s)),c('trace_trap',s)]),
                      eq(c('trace_cause',s),bv(1,32))))
    result.append(imp(both([neg(c('x_valid',s)),c('m_valid',s),neg(c('m_ready',s))]),eq(c('x_rd',s),c('m_rd',s))))
    for j in [1,2]:
        result += [imp(both([c('x_valid',s),c('m_valid',s)]),eq(c(f'x_mem_hit{j}',s),eq(c(f'x_rs{j}',s),c('m_rd',s)))),
                   imp(both([c('x_valid',s),c('w_valid',s)]),eq(c(f'x_wb_hit{j}',s),eq(c(f'x_rs{j}',s),c('w_rd',s)))),
                   imp(both([c('x_valid',s),eq(c(f'x_rs{j}',s),bv(0,5))]),eq(c(f'x_r{j}',s),bv(0,32))),imp(both([c('x_valid',s),eq(c(f'x_rs{j}',s),bv(0,5))]),eq(c(f'x_src{j}',s),bv(0,32))),
                   imp(both([c('m_valid',s),eq(c(f'm_rs{j}',s),bv(0,5))]),eq(c(f'm_r{j}',s),bv(0,32))),
                   imp(both([c('trace_valid',s),eq(c(f'trace_rs{j}',s),bv(0,5))]),eq(c(f'trace_rs{j}_data',s),bv(0,32)))]
    return both(result)


def local_contract(s='s'):
    ready=ite(eq(slice_(c('formal_op',s),2,2),'#b1'),c('formal_div_ready',s),c('formal_mul_ready',s))
    return imp(both([c('formal_busy',s),ready]),
               eq(c('formal_engine_result',s),isa(c('formal_a',s),c('formal_b',s),c('formal_op',s))))


def unit_binding(k):
    div=k>=4
    args=[eq(c('formal_latched_'+('div' if div else 'mul')+'_'+x),c('formal_'+x)) for x in ['a','b']]
    ready=c('formal_div_ready' if div else 'formal_mul_ready')
    instance='muldiv_unit.'+('divider' if div else 'multiplier')
    actual=c(instance+'.result')
    if div:
        args += [eq(c('formal_latched_na'),both(['true' if k%2==0 else 'false',eq(slice_(c('formal_a'),31,31),'#b1')])),
                 eq(c('formal_latched_nb'),both(['true' if k%2==0 else 'false',eq(slice_(c('formal_b'),31,31),'#b1')])),
                 eq(c('formal_latched_rem'),'true' if k>=6 else 'false')]
        selected=actual
    else:
        args += [eq(c('formal_latched_sa'),'true' if k in [1,2] else 'false'),
                 eq(c('formal_latched_sb'),'true' if k==1 else 'false')]
        selected=lo(actual,32) if k==0 else slice_(actual,63,32)
    args += [eq(c(instance+'.state'),bv(7 if div else 4,4 if div else 3)),
             neg(c(instance+'.reset')),eq(c('formal_engine_result'),selected),eq(c('formal_unit_op'),bv(k,3))]
    return both([c('formal_busy'),ready,eq(c('formal_op'),bv(k,3))]),both(args)


def rvfi_goal(opcode=None,wrong=False):
    insn=n('rvfi_insn');a=n('rvfi_rs1_rdata');b=n('rvfi_rs2_rdata');rd=n('rvfi_rd_addr')
    valid=both([n('rvfi_valid'),is_m(insn)]+([] if opcode is None else [eq(operation(insn),bv(opcode,3))]))
    value=ite(eq(rd,bv(0,5)),bv(0,32),isa(a,b,operation(insn)))
    if wrong:value=op('bvadd',value,bv(1,32))
    return valid,both([
        neg(n('rvfi_trap')),neg(n('rvfi_mem_fault')),
        imp(eq(n('rvfi_rs1_addr'),bv(0,5)),eq(a,bv(0,32))),
        imp(eq(n('rvfi_rs2_addr'),bv(0,5)),eq(b,bv(0,32))),
        eq(n('rvfi_rs1_addr'),slice_(insn,19,15)),eq(n('rvfi_rs2_addr'),slice_(insn,24,20)),
        eq(rd,slice_(insn,11,7)),eq(n('rvfi_rd_wdata'),value),
        eq(n('rvfi_pc_wdata'),op('bvadd',n('rvfi_pc_rdata'),bv(4,32))),
        eq(n('rvfi_mem_rmask'),bv(0,4)),eq(n('rvfi_mem_wmask'),bv(0,4))])


def prefix(model,proved=True):
    text='(set-option :timeout 60000)\n'+model+'\n'
    text+='(declare-fun ISA ((_ BitVec 32) (_ BitVec 32) (_ BitVec 3)) (_ BitVec 32))\n'
    for s in ['s','t']:
        text+=f'(declare-fun {s} () |transport_top_s|)\n(assert (|transport_top_h| {s}))\n'
        text+='(assert '+neg(n('clock',s))+')\n'
    text+='(assert (|transport_top_t| s t))\n'
    if proved:
        text+='(assert '+c('formal_initialized')+')\n(assert (|transport_top_a| t))\n'
        text+='(assert '+neg(c('reset'))+')\n'
    return text


def queries(model):
    tasks={}
    # Reset establishes the invariant regardless of any stale datapath state.
    base=prefix(model,False)+'(assert '+c('reset')+')\n'
    tasks['base']=base+'(assert (not '+invariant('t')+'))\n(check-sat)\n'
    tasks['base_premise']=base+'(check-sat)\n'
    step=prefix(model)+'(assert '+invariant('s')+')\n(assert '+local_contract()+')\n'
    tasks['step']=step+'(assert (not '+invariant('t')+'))\n(check-sat)\n'
    tasks['step_premise']=step+'(check-sat)\n'
    for k in range(8):
        ready,binding=unit_binding(k)
        body=prefix(model)+'(assert '+ready+')\n'
        tasks[f'unit{k}']=body+'(assert (not '+binding+'))\n(check-sat)\n'
        tasks[f'unit{k}_premise']=body+'(check-sat)\n'
        valid,goal=rvfi_goal(k)
        body=prefix(model)+'(assert '+invariant('s')+')\n(assert '+valid+')\n'
        tasks[f'retire{k}']=body+'(assert (not '+goal+'))\n(check-sat)\n'
        tasks[f'retire{k}_premise']=body+'(check-sat)\n'
    valid,goal=rvfi_goal(0,True)
    tasks['negative_retire']=prefix(model)+'(assert '+invariant('s')+')\n(assert '+valid+')\n(assert (not '+goal+'))\n(check-sat)\n'
    # With the local arithmetic theorem removed, the schema must not pass by
    # proving a vacuous or unrelated property; actual RTL data are still there.
    tasks['negative_missing_contract']=prefix(model)+'(assert '+invariant('s')+')\n(assert (not '+invariant('t')+'))\n(check-sat)\n'
    return tasks


def main():
    subprocess.run([sys.executable,str(Path(__file__).with_name('m_transport_audit.py'))],cwd=ROOT,check=True)
    report_path=TRANSPORT/'results.json';report=json.loads(report_path.read_text())
    proof=next(r for r in report['checks'] if r['name']=='prove')
    model_path=TRANSPORT/'prove/model/design_smt2.smt2'
    assert proof['status']=='PASS' and sha(model_path)==proof['model_sha256']
    OUT.mkdir(parents=True,exist_ok=True);results=[]
    for name,text in queries(model_path.read_text()).items():
        cfg=OUT/(name+'.smt2');cfg.write_text(text)
        run=subprocess.run([Z3,cfg],capture_output=True,text=True,timeout=75)
        log=cfg.with_suffix('.log');log.write_text(run.stdout+run.stderr)
        expected='sat' if name.endswith('_premise') or name.startswith('negative_') else 'unsat'
        assert run.returncode==0 and run.stdout.strip()==expected and not run.stderr,(name,run.stdout,run.stderr)
        results.append(dict(name=name,status=expected,input_sha256=sha(cfg),log_sha256=sha(log)))
        print('M_RETIREMENT',name,expected,flush=True)
    result=dict(status='PASS_CONDITIONAL_RETIREMENT',queries=results,
        sources={str(p):sha(p) for p in [report_path,model_path,Path(__file__),Path(__file__).with_name('m_transport_audit.py')]},
        actual_rtl_and_adapter=True,datapath_cuts=0,
        premise='Whenever an actual M engine is ready for its accepted operands, its selected result equals ISA(a,b,op). This local premise must be discharged by booth_transaction + srt_result and the independently proved m_transport control/operand bindings.',
        proved='For any pure ISA function satisfying the local engine theorem, actual full-core M retirement agrees with that function, register addresses, pc+4, no traps and zero memory masks. Proof is unbounded induction from reset, with arbitrary bus delays/errors/interrupts and later resets.',
        full_core_m_closed=False,pending='Discharge the sole arithmetic premise and instantiate ISA with the pinned M result contract/RVFI model.')
    (OUT/'results.json').write_text(json.dumps(result,indent=2)+'\n')
    print('M_RETIREMENT_CONDITIONAL_PASS')

if __name__=='__main__':main()
