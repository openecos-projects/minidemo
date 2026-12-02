#!/usr/bin/env python3
"""Audit current all-input adder/SRT math proofs and original BTOR witnesses."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/rv32_core/formal_datapath'
BTORSIM=Path(str(formal_bin() / 'btorsim'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def current(mapping):
    for name,digest in mapping.items():assert sha(Path(name))==digest,name
def main():
    p=OUT/'results.json';r=json.loads(p.read_text());current(r['sources']);current(r['generated'])
    assert {row['name'] for row in r['checks']}=={'add32','add36','add64','srt','srt_cover','negative'}
    original=(ROOT/'ip/rv32_core/rtl/rv32_add32.sv').read_text();needle='assign c[0]=cin;'
    assert original.count(needle)==1
    assert (OUT/'bad_carry.sv').read_text()==original.replace(needle,"assign c[0]=1'b0;")
    extra='    always @* begin\n'+''.join(f'        cover(digit=={d});\n' for d in [-2,-1,0,1,2])+'    end\n'
    observed=(OUT/'srt_covers.sv').read_text();assert observed.count(extra)==1
    assert observed.replace(extra,'',1)==(ROOT/'ip/rv32_core/formal/srt_step_formal.sv').read_text()
    for row in r['checks']:
        name=row['name'];base=OUT/name;expected='FAIL' if name=='negative' else 'PASS'
        assert row['status']==expected and row['returncode']==(2 if name=='negative' else 0)
        assert (base/'status').read_text().split()[0]==expected
        assert sha(base.with_suffix('.sby'))==row['config_sha256']
        current(row['files'])
        for filename,digest in row['files'].items():assert sha(base/'src'/Path(filename).name)==digest
        if name not in ['srt_cover','negative']:
            model=base/'model/design_smt2.smt2';assert sha(model)==row['model_sha256']
            log=(base/'logfile.txt').read_text()
            assert 'returned pass for basecase' in log and 'returned pass for induction' in log
            text=model.read_text()
            assert text.count('; yosys-smt2-assert ')==(8 if name=='srt' else 1)
            assert text.count('; yosys-smt2-assume ')==(2 if name=='srt' else 0)
        else:
            model=base/'model/design_btor.btor';assert sha(model)==row['model_sha256']
            traces=sorted((base/'engine_0').glob('trace*.wit'))
            assert {p.name:sha(p) for p in traces}==row['witnesses']
            assert len(traces)==(1 if name=='negative' else 5)
            for trace in traces:
                replay=subprocess.run([BTORSIM,'-c',model,trace],text=True,capture_output=True,timeout=60)
                assert replay.returncode==0,(trace,replay.stderr)
            if name=='srt_cover':assert {p.read_text().splitlines()[1] for p in traces}=={f'b{i}' for i in range(5)}
    result=dict(status='PASS',reports={str(p):sha(p)},sources=r['sources'],proofs=4,cover_replays=5,
        negative_controls=1,validator_sha256=sha(Path(__file__)),scope=r['scope'])
    (OUT.parent/'datapath_acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('DATAPATH_ACCEPTANCE_PASS all_input_adders=32,36,64 normalized_SRT_step=PASS covers=5 negative=1')
if __name__=='__main__':main()
