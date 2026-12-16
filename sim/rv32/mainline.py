#!/usr/bin/env python3
"""Run and audit the ROM/9T/CDG mainline with distinct functional/backend evidence."""
import argparse,json,re,subprocess,sys,time
from pathlib import Path
from build import sha
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend/ics55_main'))
from common import libraries
from acceptance import compiled

GATE_RECOVERY = ('valid_flash','strap','strap_43','strap_44','payload_crc',
                 'truncated_magic_2','framing_magic_0','framing_full_shift','queued_embedded')


def compare_recovery(base):
    def cases(directory,profile):
        record=json.loads((directory/'results.json').read_text())
        assert record['status']=='PASS' and record['profile']==profile
        tests={row['name']:row for row in record['tests']}
        assert len(tests)==len(record['tests']) and set(GATE_RECOVERY)<=tests.keys()
        results={}
        for name in GATE_RECOVERY:
            row=tests[name]
            log=directory/f'{name}.log'
            assert sha(log)==row['log_sha256']
            for kind in ('flash','packet'):
                assert sha(directory/f'{name}_{kind}.bin')==row[kind+'_sha256']
            passes=re.findall(r'^BOOT_RECOVERY_PASS scenario=(\S+) (.+)$',log.read_text(),re.M)
            assert len(passes)==1 and passes[0][0]==name,log
            results[name]=(row['flash_sha256'],row['packet_sha256'],passes[0][1])
        return results
    rtl=base/'functional/recovery'
    gate=base/'backend/gate_recovery'
    assert sha(rtl/'good.bin')==sha(gate/'good.bin')
    reference=cases(rtl,'rtl')
    mapped=cases(gate,'gate')
    for name in GATE_RECOVERY:
        assert reference[name]==mapped[name],f'RTL/gate recovery mismatch: {name}'


# Reports are outputs. The orchestration entry records commands and its own
# version separately; acceptance binds the invoked test/build scripts.
NON_INPUTS={'backend/ics55_main/results.json','sim/rv32/mainline.py','sim/rv32/mainline_test.py',
            'backend/ics55_main/repair_detail.py',
            'backend/ics55_main/pin_access.py'} # Bound by the physical-stage input manifest.
def design_inputs(values):
    return {name:digest for name,digest in values.items() if name not in NON_INPUTS}

def snapshot():
    names=subprocess.check_output(['git','ls-files','-z'],cwd=ROOT).decode().split('\0')
    return design_inputs({n:sha(ROOT/n) for n in sorted(names) if n and (ROOT/n).is_file() and
            Path(n).suffix not in ['.md'] and not n.startswith('.github/')})

def inventory(directory):
    return {str(p.relative_to(directory)):sha(p) for p in sorted(directory.rglob('*'))
            if p.is_file() and p!=directory/'results.json'}

def verify_stage(directory,record):
    assert record.get('artifacts'), 'Missing immutable child-artifact inventory'
    assert record['artifacts']==inventory(directory), f'Changed stage artifacts: {directory}'
    for path in directory.rglob('*.manifest.json'):
        contents=json.loads(path.read_text())
        if contents.get('status')=='PASS_COMPILED_INPUTS':
            compiled(path.with_name(path.name.removesuffix('.manifest.json')))
        elif contents.get('status')=='PASS_PACKED_IMAGE':
            image=path.with_name(path.name.removesuffix('.manifest.json'))
            assert sha(image)==contents['image_sha256']
            for name,digest in contents['inputs'].items():assert sha(name)==digest

def execute(command,directory,label,record):
    command=list(map(str,command));log=directory/(label+'.log');begin=time.time()
    with log.open('w') as stream:
        r=subprocess.run(command,cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT)
    row={'command':command,'exit_code':r.returncode,'seconds':time.time()-begin,'log':str(log),'log_sha256':sha(log)}
    record['commands'].append(row)
    (directory/'results.json').write_text(json.dumps(record,indent=2)+'\n')
    if r.returncode:raise SystemExit(f'FAILED: {label}; see {log}')
    print('MAINLINE_STAGE_PASS',label,flush=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',required=True)
    p.add_argument('--backend-run',help='Separately recorded physical run using the same logical design')
    p.add_argument('--stage',choices=['functional','backend','audit','all'],default='all')
    p.add_argument('--reuse-backend',action='store_true',help='Audit a completed, content-matching backend run and run gate recovery');a=p.parse_args()
    assert re.fullmatch(r'[A-Za-z0-9_-]+',a.run)
    backend_name=a.backend_run or a.run
    assert re.fullmatch(r'[A-Za-z0-9_-]+',backend_name)
    base=ROOT/'build/mainline'/a.run;backend=ROOT/'build/pdk_ics55_main'/backend_name
    python=sys.executable
    def py(name,*args):return [python,ROOT/name,*args]
    for stage in (['functional','backend','audit'] if a.stage=='all' else [a.stage]):
        if stage=='backend' and not a.reuse_backend and backend.exists():
            raise SystemExit(f'Backend directory already exists: {backend}. Select a fresh name or audit a completed run with --reuse-backend.')
        out=base/stage;out.mkdir(parents=True) # Preserve failed and completed runs.
        record={'status':'RUNNING','sources':snapshot(),'backend_run':backend_name,'orchestrator_sha256':sha(Path(__file__)),'commands':[]}
        def run(command,label):execute(command,out,label,record)
        if stage=='functional':
            run(py('tools/check_repository.py'),'repository')
            run(py('sim/rv32/build_test.py'),'build_negative')
            run(py('backend/ics55_main/audit_test.py'),'audit_negative')
            run(py('backend/ics55_main/acceptance_test.py'),'policy_negative')
            run(py('ip/bootrom/sim/image_build_test.py'),'image_build_negative')
            run(py('ip/bootrom/tools/build_rom.py','--check','--out',out/'rom_firmware'),'rom_reproducibility')
            run(py('ip/bootrom/sim/protocol_test.py'),'image_format')
            run(py('ip/bootrom/sim/unit.py','--out',out/'unit','--firmware',out/'rom_firmware/boot.bin'),'rom_unit')
            run(py('ip/bootrom/sim/ppa.py','--out',out/'ppa'),'rom_ppa')
            run(py('ip/bootrom/sim/unit.py','--mapped',out/'ppa','--out',out/'gate_unit','--firmware',out/'rom_firmware/boot.bin'),'rom_mapped_unit')
            run(py('ip/bootrom/sim/macro_test.py','--out',out/'rom_macro'),'rom_macro')
            run(['make','JOBS=2',f'RV32_OUT={out / "soc"}','rv32-lint','rv32-test'],'soc_rtl')
            run(py('ip/bootrom/sim/recovery_test.py','--out',out/'recovery','--jobs','8'),'recovery')
            run(py('ip/bootrom/sim/negative_bss.py','--recovery',out/'recovery','--out',out/'negative_bss'),'bss_negative')
            for mutation in [None,'owner','backpressure']:
                name='fabric_'+(mutation or 'good')
                command=py('sim/rv32/fabric_test.py','--out',out/name,'--rom-image',out/'rom_firmware/boot.bin')
                if mutation:command+=['--mutation',mutation]
                run(command,name)
            run(py('sim/rv32/benchmark.py','--out',out/'benchmark'),'benchmark')
        elif stage=='backend':
            if not a.reuse_backend:
                backend.mkdir(parents=True)
                run(py('sim/rv32/soc_synth.py','--out',backend/'synthesis','--std-lib',libraries()[0],'--abc-driver','BUFX2_9TSVT'),'synthesis')
                for step in ['chip','sta']:
                    run(py('backend/ics55_main/run.py','--run',backend_name,'--stage',step),step)
                run(py('backend/ics55_main/constraint_audit.py','--run',backend_name),'constraint_audit')
                for step in ['physical','post-route']:
                    run(py('backend/ics55_main/run.py','--run',backend_name,'--stage',step),step)
                for step in ['gate','equivalence']:
                    run(py('backend/ics55_main/verification.py','--run',backend_name,'--stage',step),step)
                run(py('backend/ics55_main/parasitic_audit.py','--run',backend_name),'estimated_rc_coverage')
            run(py('backend/ics55_main/summarize.py','--run',backend_name,'--require-clean','--out',out/'backend_audit.json'),'backend_audit')
            run(py('ip/bootrom/sim/recovery_test.py','--gate',backend/'verification','--out',out/'gate_recovery',
                   '--jobs','8','--cases',*GATE_RECOVERY),'gate_recovery')
        else:
            run(py('sim/rv32/mainline_test.py'),'input_classification')
            for name in ['functional','backend']:
                prior=json.loads((base/name/'results.json').read_text())
                if name=='backend':assert prior.get('backend_run',a.run)==backend_name,'Backend run selection mismatch'
                assert prior['status']=='PASS' and design_inputs(prior['sources'])==snapshot(),f'{name}: source mismatch or incomplete'
                required={'repository','build_negative','audit_negative','rom_reproducibility','image_format',
                          'policy_negative','image_build_negative','rom_unit','rom_ppa','rom_mapped_unit','rom_macro','soc_rtl','recovery','bss_negative',
                          'fabric_good','fabric_owner','fabric_backpressure','benchmark'} if name=='functional' else {'backend_audit','gate_recovery'}
                assert required<={Path(c['log']).stem for c in prior['commands']},f'{name}: missing required checks'
                verify_stage(base/name,prior)
                for command in prior['commands']:
                    assert command['exit_code']==0 and sha(Path(command['log']))==command['log_sha256']
            compare_recovery(base)
            run(py('backend/ics55_main/summarize.py','--run',backend_name,'--require-clean','--previous-audit',base/'backend/backend_audit.json',
                   '--out',out/'backend_audit.json'),'backend_reaudit')
        assert record['sources']==snapshot(),'Source inputs changed during stage'
        record['artifacts']=inventory(out)
        record['status']='PASS'
        record['scope']='Functional regression and internal 100 MHz five-library-corner route checks with typical estimated RC. No IO/power ring, extraction or foundry signoff.'
        (out/'results.json').write_text(json.dumps(record,indent=2)+'\n')
        print('MAINLINE_PASS',stage,flush=True)
if __name__=='__main__':main()
