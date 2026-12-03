#!/usr/bin/env python3
"""Audit RVFI simulations and current formal results without treating timeout as pass."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import argparse,concurrent.futures,hashlib,json,re,subprocess,sys
from pathlib import Path
from generate import ROOT,OUT
sys.path.insert(0,str(ROOT/'ip/rv32_core/sim'))
from build_manifest import validate
BASE=ROOT/'build/rv32_core/rvfi_formal'
JOBS=BASE/'cores/ecos/checks'
BTORSIM=Path(str(formal_bin() / 'btorsim'))


def read(p):return json.loads(p.read_text())
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def current(sources):
    for name,value in sources.items():assert digest(ROOT/name)==value,name


def replay_cover(name,directory=None):
    """Check every raw BTOR witness, including any YW conversion failures.

    The register memory is indexed 1..31. This tool's YW map records size=31
    without the lower bound, so wit2yw rejects a valid BTOR initial index 31.
    btorsim checks the unmodified witness against the exact transition model.
    We do not discard those states, rewrite witnesses or skip any properties.
    """
    job=JOBS/name
    model=job/'model/design_btor.btor'
    traces=sorted((directory or job/'engine_0').glob('trace*.wit'))
    assert len(traces)==4,(name,'expected all four stock instruction covers')
    properties=set();checks=[]
    for p in traces:
        header=p.read_text().splitlines()[:2]
        assert header[0]=='sat' and re.fullmatch(r'b[0-3]',header[1]),(name,header)
        properties.add(header[1])
        run=subprocess.run([str(BTORSIM),'-c',str(model),str(p)],text=True,
                           stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=60)
        assert run.returncode==0,(name,p.name,run.stdout)
        checks.append({'witness':p.name,'sha256':digest(p),'returncode':run.returncode})
    assert properties=={'b0','b1','b2','b3'},name
    return name,{'model_sha256':digest(model),
                 'btorsim_sha256':digest(BTORSIM.parent.parent/'libexec/btorsim'),'checks':checks}


def assess_cover(name):
    try:
        key,result=replay_cover(name)
        return key,dict(result,accepted=True)
    except (AssertionError,subprocess.TimeoutExpired) as error:
        return name,{'accepted':False,'reason':str(error)}


def negative_control(name):
    job=JOBS/name
    witness=next((job/'engine_0').glob('trace*.wit')).read_text()
    witness,count=re.subn(r'(^\d+ )0( reset@1$)',r'\g<1>1\2',witness,flags=re.M)
    assert count==1,'negative control must change the reset input after initialization'
    path=OUT/'witness_negative.wit';path.write_text(witness)
    run=subprocess.run([str(BTORSIM),'-c',str(job/'model/design_btor.btor'),str(path)],
                       text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=60)
    assert run.returncode!=0,'witness checker accepted deliberately invalid reset input'
    return {'check':name,'returncode':run.returncode,'diagnostic':run.stdout.strip()}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--allow-incomplete',action='store_true')
    args=parser.parse_args()
    for profile in ['core_rvfi','arch_rvfi']:validate(profile)
    native=read(ROOT/'build/rv32_core/results.json');rvfi=read(ROOT/'build/rv32_core/core_rvfi/results.json')
    # The only native-runner changes add profile names and hash bookkeeping.
    # Require all RTL, C++ scoreboards and other captured behavioral inputs to
    # remain identical, as well as program data, waits and outcomes below.
    historical_runners={'ip/rv32_core/sim/build_manifest.py','ip/rv32_core/sim/run.py'}
    for name,value in native['sources'].items():
        if name not in historical_runners:assert digest(ROOT/name)==value,name
    assert len(native['tests'])==len(rvfi['tests'])==100 and native['tests']==rvfi['tests']
    native=read(ROOT/'build/rv32_core/arch/results.json');rvfi=read(ROOT/'build/rv32_core/arch_rvfi/results.json')
    current(native['sources'])
    assert len(native['tests'])==len(rvfi['tests'])==160
    for a,b in zip(native['tests'],rvfi['tests']):
        assert (a['test'],a['waits'],a['elf_sha256'])==(b['test'],b['waits'],b['elf_sha256'])
        assert a['result'].split(' cycles=')[1]==b['result'].split(' cycles=')[1]
    models=read(OUT/'models/manifest.json')
    assert {n for n,v in models['files'].items() if v['modified']}=={'insn_div.v','insn_rem.v'}
    modeltest=read(OUT/'model_test/results.json');current(modeltest['sources'])
    assert modeltest['result'].startswith('MODEL_PASS checks=1010832 ')
    current(read(BASE/'inputs.json')['sources'])
    configured={p.stem for p in JOBS.glob('*.sby') if not re.search(r'_retry(?:_[a-z0-9]+)?$',p.stem)}
    assert len(configured)==149
    evidence={name:[] for name in configured}
    for report in BASE.glob('*results.json'):
        obj=read(report)
        if 'inputs' not in obj or 'checks' not in obj:continue
        current(obj['inputs']['sources'])
        for row in obj['checks']:
            name=row['check'];canonical=re.sub(r'_retry(?:_[a-z0-9]+)?$','',name)
            assert canonical in evidence,name
            assert digest(JOBS/(name+'.sby'))==row['config_sha256'],name
            engine=re.search(r'\[engines\]\n([^\n]+)',(JOBS/(name+'.sby')).read_text()).group(1)
            assert engine in ['btor btormc','btor btormc --checkall','abc bmc3','smtbmc z3','smtbmc boolector'], \
                (name,'unreviewed engine options may change proof bounds')
            status=(JOBS/name/'status').read_text().split()[0]
            assert status==row['status'],name
            if canonical!=name:
                normalize=lambda s:re.sub(r'timeout \d+','timeout LIMIT',re.sub(r'\[engines\]\n[^\n]+','[engines]\nENGINE',s))
                assert normalize((JOBS/(name+'.sby')).read_text())==normalize((JOBS/(canonical+'.sby')).read_text()),name
            if status=='PASS':
                assert row['returncode']==0,name
            evidence[canonical].append(row)
    covers=sorted({r['check'] for n,rows in evidence.items() if n.startswith('cover_')
                   for r in rows if r['status']=='PASS'})
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        witnesses=dict(pool.map(assess_cover,covers))
    for name,rows in evidence.items():
        for row in rows:
            row['accepted']=row['status']=='PASS' and (not name.startswith('cover_') or witnesses[row['check']]['accepted'])
    direct=BASE/'direct_cover_results.json'
    if direct.exists():
        obj=read(direct);current(obj['inputs']['sources'])
        assert obj['script_sha256']==digest(ROOT/'ip/rv32_core/rvfi/cover_witness.py')
        for row in obj['cover_witnesses']:
            name=row['check'];assert name in evidence and name.startswith('cover_')
            assert digest(JOBS/(name+'.sby'))==row['config_sha256']
            assert digest(JOBS/name/'model/design_btor.btor')==row['model_sha256']
            assert digest(JOBS/name/'model/design_btor.ywb')==row['mapping_sha256']
            assert digest(Path(row['initial_file']))==row['initial_sha256']
            _,replay=replay_cover(name,Path(row['directory']))
            assert replay==row['replay']
            witnesses[name+'@direct']=dict(replay,accepted=True)
            evidence[name].append({'check':name,'status':'COVER_REPLAY_PASS','accepted':True,
                                   'scope':row['scope'],'depth':row['depth'],'instruction':row['instruction']})
    # The register proof keeps the original checker/bound/assumptions, adds
    # proved state invariants, and broadens only x_result to arbitrary data.
    # Its independent structural and witness auditor must pass on every run.
    subprocess.run([sys.executable,str(ROOT/'ip/rv32_core/formal/register_audit.py')],cwd=ROOT,check=True)
    register_path=ROOT/'build/rv32_core/register_flow_acceptance.json'
    register=read(register_path)
    assert register['status']=='PASS' and register['stock_check']=='reg_ch0'
    assert register['stock_config_sha256']==digest(JOBS/'reg_ch0.sby')
    evidence['reg_ch0'].append(dict(check='reg_ch0',status='INDUCTIVE_ABSTRACTION_PASS',accepted=True,
        report=str(register_path),report_sha256=digest(register_path),scope=register['scope']))
    subprocess.run([sys.executable,str(ROOT/'ip/rv32_core/formal/imem_audit.py')],cwd=ROOT,check=True)
    imem_path=ROOT/'build/rv32_core/imem_flow_acceptance.json';imem=read(imem_path)
    assert imem['status']=='PASS' and len(imem['proofs'])==2
    for name in ['bus_imem_ch0','bus_imem_fault_ch0']:
        assert imem['stock_configs'][name]==digest(JOBS/(name+'.sby'))
        evidence[name].append(dict(check=name,status='INDUCTIVE_ABSTRACTION_PASS',accepted=True,
            report=str(imem_path),report_sha256=digest(imem_path),scope=imem['scope']))
    # A separate complete compositional proof discharges M arithmetic without
    # changing the original bounded jobs or reclassifying their TIMEOUT status.
    subprocess.run([sys.executable,str(ROOT/'ip/rv32_core/formal/m_extension_close.py')],cwd=ROOT,check=True)
    m_path=ROOT/'build/rv32_core/m_extension_acceptance.json';m_proof=read(m_path)
    assert m_proof['status']=='PASS_M_EXTENSION' and m_proof['full_core_m_closed']
    assert not m_proof['unproved_arithmetic_premises']
    stock_m_bmc={}
    for instruction in m_proof['instructions']:
        name='insn_'+instruction+'_ch0'
        assert m_proof['stock_configs'][name]==digest(JOBS/(name+'.sby'))
        stock_m_bmc[name]=[r['status'] for r in evidence[name]]
        evidence[name].append(dict(check=name,status='COMPOSITIONAL_UNBOUNDED_PASS',accepted=True,
            report=str(m_path),report_sha256=digest(m_path),scope=m_proof['scope']))
    failed=sorted(n for n,rows in evidence.items() if any(r['status']=='FAIL' for r in rows))
    passed=sorted(n for n,rows in evidence.items() if n not in failed and any(r['accepted'] for r in rows))
    incomplete={n:[r['status'] if r['status']!='PASS' else 'REJECTED_WITNESS' for r in rows] or ['NOT_FINISHED']
                for n,rows in evidence.items() if n not in passed}
    accepted_covers=[n for n in covers if witnesses[n]['accepted']]
    negative=negative_control(accepted_covers[0]) if accepted_covers else None
    groups={
        'instruction_assertions':lambda n:n.startswith('insn_'),
        'instruction_covers':lambda n:n.startswith('cover_'),
        'consistency_assertions':lambda n:not n.startswith(('insn_','cover_')),
    }
    summary={key:{'passed':sum(select(n) for n in passed),'total':sum(select(n) for n in configured)}
             for key,select in groups.items()}
    result={'simulation':'PASS','spike_tests':100,'act4_tests':160,'native_cycles_and_results_identical':True,
            'models':models,'model_test':modeltest['result'],'formal_passed':passed,'formal_incomplete':incomplete,'formal_failures':failed,
            'formal_summary':summary,'stock_m_bmc':stock_m_bmc,'m_compositional_report_sha256':digest(m_path),'formal_inputs_sha256':digest(BASE/'inputs.json'),
            'validator_sha256':digest(Path(__file__)),
            'formal_evidence':evidence,'cover_witness_replay':witnesses,'witness_negative_control':negative,
            'scope':'RVFI base+MEM_FAULT+BUS; bounded checks plus audited register/imem induction at original check points; '
                    'M instructions closed by audited compositional unbounded proof; CSR tuples audited separately in rvfi_csr; all-instruction full-core induction not completed'}
    (OUT/'acceptance.json').write_text(json.dumps(result,indent=2)+'\n')
    print('RVFI_AUDIT',json.dumps({'simulation':'PASS',**summary,'formal_incomplete':len(incomplete)}))
    assert not failed, 'formal FAIL must be resolved; --allow-incomplete does not waive counterexamples'
    if not args.allow_incomplete:assert not incomplete,'formal acceptance incomplete; see acceptance.json'


if __name__=='__main__':main()
