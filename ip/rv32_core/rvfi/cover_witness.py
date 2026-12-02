#!/usr/bin/env python3
"""Construct and replay M-instruction covers on the original BTOR model.

This searches concrete input traces, not universal properties. The CPU model,
its assumptions and its four cover expressions remain unmodified. In particular,
zero operands exercise legal divide-by-zero behavior, not general SRT correctness.
"""
import argparse,hashlib,json,subprocess
from pathlib import Path
from generate import ROOT,OUT
from audit import BASE,JOBS,BTORSIM,replay_cover


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def make_witness(name):
    assert name in ['mul','mulh','mulhsu','mulhu','div','divu','rem','remu']
    check=f'cover_insn_{name}_ch0';job=JOBS/check
    model=job/'model/design_btor.btor';mapping=job/'model/design_btor.ywb'
    initial_file=job/'engine_0/trace0.wit'
    assert initial_file.exists(),f'{check}: run the normal cover job first to obtain initial-state choices'
    raw=initial_file.read_text();initial=raw.split('#0\n',1)[1].split('@0\n',1)[0]
    records=[line.split() for line in model.read_text().splitlines() if line and not line.startswith(';')]
    state_ids=[int(f[0]) for f in records if f[1]=='state']
    assigned={int(f[3]) for f in records if f[1] in ['init','next']}
    mapping_obj=json.loads(mapping.read_text())
    assert len(state_ids)==len(mapping_obj['states'])
    # Only free states (anyseq) are assigned after time zero. Never overwrite
    # a CPU state transition to manufacture a successful retirement.
    free={i:v for i,v in enumerate(mapping_obj['states']) if state_ids[i] not in assigned}
    assert all(isinstance(v,list) and len(v)==1 for v in free.values())
    for f in records:
        if f[1]=='sort' and f[2]=='bitvec' and f[0]=='1':assert f[3]=='1'
    depth=int(next(s.split()[1] for s in (JOBS/(check+'.sby')).read_text().splitlines() if s.startswith('depth ')))-1
    op=['mul','mulh','mulhsu','mulhu','div','divu','rem','remu'].index(name)
    instruction=0x020001b3+(op<<12)  # op x3,x0,x0
    out=OUT/'direct_covers'/check;out.mkdir(parents=True,exist_ok=True)
    for delay in range(depth):
        lines=['sat','b3']
        for step in range(depth+1):
            lines.append(f'#{step}')
            if step==0:lines.extend(initial.strip().splitlines())
            else:
                for index,values in free.items():
                    width=values[0]['width'];path='.'.join(values[0]['path']);value=0
                    if path.endswith('\\arbitrary_i_data'):value=instruction
                    if path.endswith(('\\allow_i','\\return_i')):value=int(step>=delay+1)
                    assert 0<=value<(1<<width)
                    lines.append(f'{index} {value:0{width}b}')
            lines.extend([f'@{step}','0 0',f'1 {int(step==0)}'])
            assert mapping_obj['inputs'][0][0]['path']==['\\clock']
            assert mapping_obj['inputs'][1][0]['path']==['\\reset']
            for index,values in enumerate(mapping_obj['inputs']):
                if index>1:lines.append(f'{index} '+ '0'*values[0]['width'])
        lines.append('.');text='\n'.join(lines)+'\n'
        trial=out/'trial.wit';trial.write_text(text)
        run=subprocess.run([str(BTORSIM),'-c',str(model),str(trial)],text=True,
                           stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=60)
        if run.returncode==0:break
    else:raise AssertionError(f'{check}: no successful concrete witness')
    for index in range(4):
        (out/f'trace{index}.wit').write_text(text.replace('sat\nb3\n',f'sat\nb{index}\n',1))
    trial.unlink()
    _,replay=replay_cover(check,out)
    row={'check':check,'directory':str(out),'config_sha256':sha(JOBS/(check+'.sby')),
         'model_sha256':sha(model),'mapping_sha256':sha(mapping),'initial_sha256':sha(initial_file),
         'initial_file':str(initial_file),'instruction':hex(instruction),'delay':delay,'depth':depth,
         'replay':replay,'scope':'concrete existential witnesses only; unrestricted original model'}
    print('RVFI_DIRECT_COVER_PASS',name,'depth',depth,'delay',delay,flush=True)
    return row


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('instructions',nargs='*',default=['div','divu','rem','remu'])
    args=parser.parse_args()
    inputs=json.loads((BASE/'inputs.json').read_text())
    for path,value in inputs['sources'].items():assert sha(Path(path))==value,path
    rows=[make_witness(name) for name in args.instructions]
    report={'inputs':inputs,'script_sha256':sha(Path(__file__)),'cover_witnesses':rows}
    (BASE/'direct_cover_results.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':main()
