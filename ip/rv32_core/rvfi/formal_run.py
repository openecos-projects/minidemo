#!/usr/bin/env python3
"""Run generated SBY jobs, check exact current inputs and record every status."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import formal_bin

import argparse,concurrent.futures,hashlib,json,os,re,subprocess,time
from pathlib import Path
from generate import ROOT
BASE=ROOT/'build/rv32_core/rvfi_formal'
JOBS=BASE/'cores/ecos/checks'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checks',nargs='*',default=['*'])
    parser.add_argument('--jobs',type=int,default=4)
    parser.add_argument('--exclude',nargs='*',default=[])
    parser.add_argument('--report',default='run_results.json')
    parser.add_argument('--engine',choices=['btor btormc','btor btormc --checkall','abc bmc3','smtbmc z3','smtbmc boolector'],
                        help='write separate retry jobs; no engine flags that can override proof bounds')
    parser.add_argument('--tag',default='retry',help='unique retry or retry_NAME suffix; keep previous evidence')
    parser.add_argument('--timeout',type=int,default=600)
    args=parser.parse_args()
    manifest=json.loads((BASE/'inputs.json').read_text())
    def current():
        for n,h in manifest['sources'].items():
            assert hashlib.sha256(Path(n).read_bytes()).hexdigest()==h,n
    current()
    tasks=sorted({p for pattern in args.checks for p in JOBS.glob(pattern+'.sby')})
    tasks=[p for p in tasks if p.stem not in args.exclude and not re.search(r'_retry(?:_[a-z0-9]+)?$',p.stem)]
    assert tasks,'no checks selected'
    if args.engine:
        retries=[]
        assert '\n' not in args.engine
        assert re.fullmatch(r'retry(?:_[a-z0-9]+)?',args.tag)
        for p in tasks:
            assert not (p.stem.startswith('cover_') and '--checkall' in args.engine), \
                'SBY merges cover properties with --checkall; it cannot establish all four covers'
            assert not p.stem.startswith('cover_') or args.engine=='btor btormc', \
                'cover acceptance currently requires four raw BTOR witnesses'
            retry=p.with_name(p.stem+'_'+args.tag+'.sby')
            assert not retry.exists(),f'{retry} exists; choose a new --tag to preserve evidence'
            text=re.sub(r'\[engines\]\n[^\n]+','[engines]\n'+args.engine,p.read_text())
            text=re.sub(r'timeout \d+',f'timeout {args.timeout}',text)
            retry.write_text(text);retries.append(retry)
        tasks=retries
    env=dict(os.environ);env['PATH']=str(formal_bin()) + ':'+env['PATH']
    def run_one(path):
        start=time.monotonic();digest=hashlib.sha256(path.read_bytes()).hexdigest()
        with path.with_suffix('.run.log').open('w') as log:
            result=subprocess.run(['sby','-f',str(path)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        status=path.with_suffix('')/'status'
        row={'check':path.stem,'config_sha256':digest,'seconds':round(time.monotonic()-start,2),
             'returncode':result.returncode,'status':status.read_text().strip().split()[0] if status.exists() else 'MISSING'}
        print('RVFI_FORMAL',json.dumps(row),flush=True)
        return row
    report={'inputs':manifest,'checks':[]}
    summary=BASE/args.report
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        futures=[pool.submit(run_one,p) for p in tasks]
        for f in concurrent.futures.as_completed(futures):
            report['checks'].append(f.result())
            temporary=summary.with_suffix('.json.tmp')
            temporary.write_text(json.dumps(report,indent=2)+'\n');temporary.replace(summary)
    current()
    assert all(r['status']=='PASS' and r['returncode']==0 for r in report['checks']), 'see recorded non-PASS checks'
    print('RVFI_FORMAL_SELECTED_PASS',len(tasks),flush=True)


if __name__=='__main__':main()
