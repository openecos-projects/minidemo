#!/usr/bin/env python3
"""Prove actual Booth/Wallace stage lemmas and all pipeline data transfers."""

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
OUT=ROOT/'build/rv32_core/formal_booth_math'
TOOLS=Path(str(formal_bin()))
RTL=ROOT/'ip/rv32_core/rtl/rv32_booth_wallace.sv'
ADDER=ROOT/'ip/rv32_core/rtl/rv32_add64.sv'
PROPERTIES=Path(__file__).with_suffix('.svh')
NAMES=['recoding','rows',*[f'compress{k}' for k in range(1,7)],'final','transfer']
MUTATIONS={
    'negative_sign':(0,"multiplier_bits={{2{sb && operand_b[31]}},operand_b,1'b0}",
                       "multiplier_bits={2'b0,operand_b,1'b0}"),
    'negative_correction':(1,'assign rows[17][bitnum]=negative[bitnum/2];',
                            "assign rows[17][bitnum]=1'b0;"),
    'negative_compress':(6,'((level4[0]&level4[1])|(level4[0]&level4[2])|(level4[1]&level4[2]))<<1;',
                          '((level4[0]&level4[1])|(level4[0]&level4[2])|(level4[1]&level4[2]))<<2;'),
    'negative_transfer':(9,'stage1[n]<=level2[n];','stage1[n]<=level2[(n+1)%8];'),
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tasks():
    rows=[dict(name=name,part=part,mode='prove',engine='smtbmc bitwuzla',
               depth=3 if part==9 else 1) for part,name in enumerate(NAMES)]
    rows.append(dict(name='cover',part=9,mode='cover',engine='btor btormc',depth=16))
    rows.extend(dict(name=name,part=values[0],mode='bmc',engine='btor btormc',
                     depth=8 if values[0]==9 else 1) for name,values in MUTATIONS.items())
    return rows


def instrument(task):
    original=RTL.read_text()
    assert original.count('endmodule')==1
    if task['name'] in MUTATIONS:
        part,before,after=MUTATIONS[task['name']]
        assert part==task['part'] and original.count(before)==1
        original=original.replace(before,after)
    extra=f"    localparam integer FORMAL_PART={task['part']};\n"+PROPERTIES.read_text()+'\n'
    return original.replace('endmodule',extra+'endmodule')


def config(task):
    files=[OUT/(task['name']+'.sv'),ADDER]
    return (f"[options]\nmode {task['mode']}\ndepth {task['depth']}\ntimeout 180\n\n"
            f"[engines]\n{task['engine']}\n\n[script]\nread -formal "+' '.join(map(str,files))+
            '\nprep -top rv32_booth_wallace\n\n[files]\n'+'\n'.join(map(str,files))+'\n')


def replay(model,witness):
    run=subprocess.run([TOOLS/'btorsim','-c',model,witness],capture_output=True,text=True,timeout=60)
    assert run.returncode==0,(witness,run.stdout,run.stderr)


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    sources=[RTL,ADDER,PROPERTIES,Path(__file__).resolve()]
    hashes={str(p):sha(p) for p in sources}
    env=dict(os.environ)
    env['PATH']=str(TOOLS)+':'+env['PATH']

    def run(task):
        name=task['name']
        source=OUT/(name+'.sv');source.write_text(instrument(task))
        job=OUT/(name+'.sby');job.write_text(config(task))
        with job.with_suffix('.run.log').open('w') as log:
            process=subprocess.run(['sby','-f',job],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        base=job.with_suffix('');status=(base/'status').read_text().split()[0]
        row=dict(task,status=status,returncode=process.returncode,config_sha256=sha(job),
                 source_sha256=sha(source),log_sha256=sha(base/'logfile.txt'))
        assert sha(source)==sha(base/'src'/source.name)
        assert sha(ADDER)==sha(base/'src'/ADDER.name)
        expected='FAIL' if name in MUTATIONS else 'PASS'
        if status==expected:
            if task['mode']=='prove':
                log=(base/'logfile.txt').read_text()
                assert 'returned pass for basecase' in log and 'returned pass for induction' in log
                model=base/'model/design_smt2.smt2';text=model.read_text()
                row['assertions']=text.count('; yosys-smt2-assert ')
                row['assumptions']=text.count('; yosys-smt2-assume ')
            else:
                model=base/'model/design_btor.btor'
                witnesses=sorted((base/'engine_0').glob('trace*.wit'))
                assert len(witnesses)==(7 if name=='cover' else 1)
                for witness in witnesses:replay(model,witness)
                row['witnesses']={p.name:sha(p) for p in witnesses}
                if name=='cover':
                    assert {p.read_text().splitlines()[1] for p in witnesses}=={f'b{k}' for k in range(7)}
            row['model_sha256']=sha(model)
        print('BOOTH_MATH',name,status,flush=True)
        return row

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        checks=list(pool.map(run,tasks()))
    assert hashes=={str(p):sha(p) for p in sources}
    report=dict(sources=hashes,checks=checks,
        scope='Actual-RTL 64-bit modular Booth/Wallace lemmas and unbounded pipeline transfers; '
              'no RTL cutpoints, no operand assumptions, initial reset for transfers only; '
              'full-core M instruction result BMC remains separate',
        composition='Recoding, corrected rows, six sum-preserving compressor layers, final addition, '
                    'and transfer lemmas support the modular product derivation documented in formal/README.md; '
                    'this is not a single solver proof of result == signed/unsigned a*b.')
    (OUT/'results.json').write_text(json.dumps(report,indent=2)+'\n')
    assert all(row['status']==('FAIL' if row['name'] in MUTATIONS else 'PASS') and
               row['returncode']==(2 if row['name'] in MUTATIONS else 0) for row in checks)


if __name__=='__main__':
    main()
