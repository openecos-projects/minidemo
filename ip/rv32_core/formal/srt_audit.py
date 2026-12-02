#!/usr/bin/env python3
"""Audit exact SRT instrumentation, unbounded lemmas and original witnesses."""
import json
from pathlib import Path
import re
import subprocess
from srt_math import ROOT,OUT,SOURCE,PROPERTIES,LEMMAS,DEPENDENCIES,TOOLS,MUTATIONS,NAMES
from srt_math import sha,source_inputs,tasks,instrument,config,integer_config
from booth_audit import clock_assumption

ASSERTIONS=[3,4,2,4,42]


def main():
    report_path=OUT/'results.json';report=json.loads(report_path.read_text())
    assert report['sources']=={str(p):sha(p) for p in source_inputs()}
    # The SYNTHESIS define may remove only three original assertions and their
    # observer process. Confirm it does not condition any functional RTL.
    original=SOURCE.read_text()
    guarded=original.split('`ifndef SYNTHESIS\n',1)
    assert len(guarded)==2
    section,tail=guarded[1].split('`endif',1)
    assert section=='''    always @(posedge clk)if(!reset && state==DIVIDE)begin
        assert(divisor[31]);
        assert(($signed(partial)<<<1)<=$signed(divisor_ext));
        assert(($signed(partial)<<<1)>=-$signed(divisor_ext));
    end
'''
    for source in [SOURCE,*DEPENDENCIES]:
        assert source.read_text().count('`ifndef SYNTHESIS')==(1 if source==SOURCE else 0)
        assert '`ifdef SYNTHESIS' not in source.read_text()
    expected_tasks=tasks();assert len(report['checks'])==len(expected_tasks)==12
    for task,row in zip(expected_tasks,report['checks']):
        assert all(row[key]==value for key,value in task.items())
        name=task['name'];job=OUT/name
        expected='FAIL' if name in MUTATIONS else 'PASS'
        assert row['status']==expected and row['returncode']==(2 if name in MUTATIONS else 0)
        assert (job/'status').read_text().split()[0]==expected
        source=job.with_suffix('.sv');cfg=job.with_suffix('.sby')
        assert source.read_text()==instrument(task) and cfg.read_text()==config(task)
        assert sha(source)==row['source_sha256']==sha(job/'src'/source.name)
        assert sha(cfg)==row['config_sha256']
        for p in DEPENDENCIES:assert sha(p)==sha(job/'src'/p.name)
        log=job/'logfile.txt';assert sha(log)==row['log_sha256']
        if task['mode']=='prove':
            model=job/'model/design_smt2.smt2';assert sha(model)==row['model_sha256']
            text=model.read_text()
            assert text.count('; yosys-smt2-assert ')==row['assertions']==ASSERTIONS[task['part']]
            assert text.count('; yosys-smt2-assume ')==row['assumptions']==(2 if task['part']==4 else 1)
            # Reuse the exact check of the clock sampling constraint. Other
            # modules in this model are combinational, so only clk is affected.
            clock_assumption(text.replace('rv32_srt4','rv32_booth_wallace'))
            proof=log.read_text()
            assert 'returned pass for basecase' in proof and 'returned pass for induction' in proof
            assert 'successful proof by k-induction' in proof
        else:
            model=job/'model/design_btor.btor';assert sha(model)==row['model_sha256']
            witnesses=sorted((job/'engine_0').glob('trace*.wit'))
            assert len(witnesses)==(11 if name=='covers' else 1)
            assert row['witnesses']=={p.name:sha(p) for p in witnesses}
            for witness in witnesses:
                result=subprocess.run([TOOLS/'btorsim','-c',model,witness],capture_output=True,text=True,timeout=60)
                assert result.returncode==0,(witness,result.stderr)
            if name=='covers':assert {p.read_text().splitlines()[1] for p in witnesses}=={f'b{k}' for k in range(11)}
    formulas=json.loads(LEMMAS.read_text())
    assert set(formulas)=={'product_base','product_step','correction','denormalize','quotient_unique','sign_restore','ghost_bound'}
    formulas['negative_product_step']=formulas['product_step'].replace('(+ (* 4 Q) digit)','(- (* 4 Q) digit)')
    assert len(report['integer_lemmas'])==8
    for row,(name,formula) in zip(report['integer_lemmas'],formulas.items()):
        assert row['name']==name
        path=OUT/(name+'.smt2');negative=name.startswith('negative')
        assert path.read_text()==integer_config(formula,negative) and sha(path)==row['input_sha256']
        assert sha(path.with_suffix('.log'))==row['log_sha256']
        expected='sat' if negative else 'unsat';assert row['status']==expected
        replay=subprocess.run([TOOLS/'z3',path],capture_output=True,text=True,timeout=130)
        assert replay.returncode==0 and replay.stdout.splitlines()[0]==expected and not replay.stderr
        assert '(error ' not in replay.stdout
        if negative:
            values={key:(-int(value[3:-1]) if value.startswith('(- ') else int(value)) for key,value in
                re.findall(r'\(define-fun (Q|D|digit) \(\) Int\s+(\(- \d+\)|-?\d+)\)',replay.stdout)}
            assert set(values)=={'Q','D','digit'}
            q,d,digit=values['Q'],values['D'],values['digit']
            assert 0<=q<=0xffffffff and 0x80000000<=d<=0xffffffff and -2<=digit<=2
            assert 4*q*d+digit*d!=(4*q-digit)*d
    # Bind the integer derivation to the exact proven observer recurrences and
    # overflow bounds. These are assertions/ghost updates, never assumptions.
    body=PROPERTIES.read_text()
    bridge=[
        'formal_scaled<=initial_negative ? formal_d : 72\'sd0;',
        "formal_q<=initial_negative ? 36'sd1 : 36'sd0;",
        'formal_q<=formal_q*4+{{33{digit[2]}},digit};',
        'formal_scaled<=formal_scaled*4+formal_digit_product;',
        'assert(digit>=-2 && digit<=2);',
        'assert(formal_q[31:0]==q_positive-q_negative);',
        'assert(formal_scaled+formal_r==$signed({8\'b0,formal_processed}));',
        'assert($signed(formal_q)<=formal_bound && $signed(formal_q)>=-formal_bound);',
        'assert(formal_scaled<formal_scaled_bound && formal_scaled>-formal_scaled_bound);',
        'assert(formal_steps==16);',
        'assert(result==formal_result);',
    ]
    for fragment in bridge:assert body.count(fragment)==1,fragment
    result=dict(status='PASS',sources=report['sources'],reports={str(report_path):sha(report_path)},
        validator_sha256=sha(Path(__file__)),helper_validator_sha256=sha(Path(__file__).with_name('booth_audit.py')),
        rtl_proofs=5,integer_lemmas=7,cover_replays=11,rtl_negative_controls=6,integer_negative_controls=1,
        no_functional_rtl_edits=True,no_datapath_cutpoints=True,
        composition_status='LEMMAS_PASS_WITH_DOCUMENTED_RTL_TO_INTEGER_DERIVATION',
        scope=report['scope'],composition=report['composition'])
    (OUT.parent/'srt_math_acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('SRT_MATH_ACCEPTANCE_PASS rtl_proofs=5 integer_lemmas=7 covers=11 negatives=7')


if __name__=='__main__':main()
