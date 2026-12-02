#!/usr/bin/env python3
"""Prove actual SRT arithmetic invariants, integer lemmas and error controls."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/rv32_core/formal_srt_math'
TOOLS=Path(str(formal_bin()))
RTL=ROOT/'ip/rv32_core/rtl'
SOURCE=RTL/'rv32_srt4.sv'
PROPERTIES=Path(__file__).with_suffix('.svh')
LEMMAS=Path(__file__).with_name('srt_integer_lemmas.json')
DEPENDENCIES=[RTL/(name+'.sv') for name in ['rv32_add32','rv32_add36','rv32_srt_step']]
NAMES=['absolute','normalize','initial','correct','sequence']
MUTATIONS={
    'negative_shift':(1,'normalized_divisor=magnitude_b<<normalize_shift;',
                       'normalized_divisor=magnitude_b>>normalize_shift;'),
    'negative_correction':(3,'.cin(!partial[35]),.sum(corrected_quotient)',
                            ".cin(1'b1),.sum(corrected_quotient)"),
    'negative_sign':(0,".cin(negative_result),.sum(signed_result)",
                      ".cin(1'b0),.sum(signed_result)"),
    'negative_digit':(4,"digit<0 ? negative_digit[1:0] : 2'b0","digit<0 ? digit[1:0] : 2'b0"),
    'negative_zero':(4,"result<=want_remainder ? a : 32'hffffffff;","result<=want_remainder ? 32'b0 : 32'hffffffff;"),
    'negative_result':(4,'result<=signed_result;',"result<=signed_result^32'b1;"),
}


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def source_inputs():return [SOURCE,*DEPENDENCIES,PROPERTIES,LEMMAS,Path(__file__).resolve()]


def tasks():
    rows=[dict(name=name,part=part,mode='prove',depth=6 if part==4 else 1,engine='smtbmc bitwuzla')
          for part,name in enumerate(NAMES)]
    rows+=[dict(name='covers',part=4,mode='cover',depth=55,engine='btor btormc')]
    rows+=[dict(name=name,part=part,mode='bmc',depth=28 if part==4 else 1,engine='btor btormc')
           for name,(part,_,_) in MUTATIONS.items()]
    return rows


def instrument(task):
    original=SOURCE.read_text();assert original.count('endmodule')==1
    if task['name'] in MUTATIONS:
        part,before,after=MUTATIONS[task['name']]
        assert part==task['part'] and original.count(before)==1
        original=original.replace(before,after)
    extra=f"    localparam integer FORMAL_PART={task['part']};\n"+PROPERTIES.read_text()+'\n'
    text=original.replace('endmodule',extra+'endmodule')
    assert text.replace(extra,'',1)==original
    return text


def config(task):
    files=[OUT/(task['name']+'.sv'),*DEPENDENCIES]
    # SYNTHESIS removes only the original three assertion statements. Their
    # normalized-divisor and signed-range properties are proved, with wider
    # arithmetic and all actual state relationships, by the sequence task.
    return (f"[options]\nmode {task['mode']}\ndepth {task['depth']}\ntimeout 300\n\n"
        f"[engines]\n{task['engine']}\n\n[script]\nread -formal -D SYNTHESIS "+' '.join(map(str,files))+
        '\nprep -top rv32_srt4\n\n[files]\n'+'\n'.join(map(str,files))+'\n')


def integer_config(formula,negative=False):
    domain='\n(assert (and (>= D 2147483648) (< D 4294967296) (>= digit (- 2)) (<= digit 2) (>= Q 0) (<= Q 4294967295)))' if negative else ''
    return '(set-logic QF_NIA)\n(set-option :timeout 120000)\n'+formula+domain+'\n(check-sat)\n'+('(get-model)\n' if negative else '')


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    hashes={str(p):sha(p) for p in source_inputs()}
    env=dict(os.environ);env['PATH']=str(TOOLS)+':'+env['PATH']
    def run(task):
        name=task['name'];source=OUT/(name+'.sv');source.write_text(instrument(task))
        job=OUT/(name+'.sby');job.write_text(config(task))
        with job.with_suffix('.run.log').open('w') as log:
            process=subprocess.run(['sby','-f',job],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        base=job.with_suffix('');status=(base/'status').read_text().split()[0]
        row=dict(task,status=status,returncode=process.returncode,config_sha256=sha(job),
            source_sha256=sha(source),log_sha256=sha(base/'logfile.txt'))
        for p in [source,*DEPENDENCIES]:assert sha(p)==sha(base/'src'/p.name)
        expected='FAIL' if name in MUTATIONS else 'PASS'
        if status==expected:
            if task['mode']=='prove':
                log=(base/'logfile.txt').read_text()
                assert 'returned pass for basecase' in log and 'returned pass for induction' in log
                model=base/'model/design_smt2.smt2';text=model.read_text()
                row['assertions']=text.count('; yosys-smt2-assert ')
                row['assumptions']=text.count('; yosys-smt2-assume ')
            else:
                model=base/'model/design_btor.btor';witnesses=sorted((base/'engine_0').glob('trace*.wit'))
                assert len(witnesses)==(11 if name=='covers' else 1)
                for witness in witnesses:
                    replay=subprocess.run([TOOLS/'btorsim','-c',model,witness],capture_output=True,text=True,timeout=60)
                    assert replay.returncode==0,(witness,replay.stderr)
                row['witnesses']={p.name:sha(p) for p in witnesses}
                if name=='covers':assert {p.read_text().splitlines()[1] for p in witnesses}=={f'b{k}' for k in range(11)}
            row['model_sha256']=sha(model)
        print('SRT_MATH',name,status,flush=True)
        return row
    def integer_proofs():
        results=[];formulas=json.loads(LEMMAS.read_text())
        # A broken quotient-digit accumulation must make its integer identity
        # satisfiable; this guards against treating unknown/error as a proof.
        formulas['negative_product_step']=formulas['product_step'].replace('(+ (* 4 Q) digit)','(- (* 4 Q) digit)')
        for name,formula in formulas.items():
            negative=name.startswith('negative');path=OUT/(name+'.smt2');path.write_text(integer_config(formula,negative))
            result=subprocess.run([TOOLS/'z3',path],capture_output=True,text=True,timeout=130)
            log=path.with_suffix('.log');log.write_text(result.stdout+result.stderr)
            expected='sat' if negative else 'unsat'
            assert result.returncode==0 and result.stdout.splitlines()[0]==expected and not result.stderr,(name,result.stdout,result.stderr)
            assert '(error ' not in result.stdout
            results.append(dict(name=name,status=expected,input_sha256=sha(path),log_sha256=sha(log)))
        return results
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        integer=pool.submit(integer_proofs)
        checks=list(pool.map(run,tasks()));algebra=integer.result()
    assert hashes=={str(p):sha(p) for p in source_inputs()}
    report=dict(sources=hashes,checks=checks,integer_lemmas=algebra,
        scope='Actual SRT RTL conditional combinational lemmas and unbounded state/normalization/recurrence/correction/output invariants; '
              'no operand assumptions or datapath cutpoints; initial reset for sequence only',
        composition='Seven exact integer lemmas connect ghost recurrence to Q*D and unsigned quotient/remainder uniqueness; '
                    'the RTL-to-integer composition is documented and audited, not a monolithic RTL / or % proof; '
                    'full-core DIV/REM RVFI assertions remain separate')
    (OUT/'results.json').write_text(json.dumps(report,indent=2)+'\n')
    assert all(row['status']==('FAIL' if row['name'] in MUTATIONS else 'PASS') and
        row['returncode']==(2 if row['name'] in MUTATIONS else 0) for row in checks)


if __name__=='__main__':main()
