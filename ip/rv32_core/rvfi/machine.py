#!/usr/bin/env python3
"""Prove machine trap/interrupt/FENCE/WFI control on the actual complete core."""
import json,os,subprocess
from pathlib import Path
from csr_pipeline import prepare,TOOLS
from csr_generate import ROOT,OUT as CSR,sha,write

OUT=CSR.parent/'machine_formal'
PROPERTIES=Path(__file__).with_suffix('.svh')


def inputs():
    files,macros=prepare();OUT.mkdir(parents=True,exist_ok=True)
    original=next(p for p in files if p.name=='rv32_core_csr_observed.sv').read_text()
    extra=PROPERTIES.read_text()+'\n';observed=original.replace('endmodule',extra+'endmodule')
    assert observed.replace(extra,'',1)==original
    core=OUT/'rv32_core_csr_observed.sv';write(core,observed)
    files=[core if p.name==core.name else p for p in files]
    models=CSR.parent/'rvfi/models';files += [models/'isa_rv32imc.v']
    files += [models/f'insn_{n}.v' for n in (models/'isa_rv32imc.txt').read_text().split()]
    return files,macros


def configuration(files,macros):
    return ('[options]\nmode prove\ndepth 6\ntimeout 240\n[engines]\nsmtbmc bitwuzla\n[script]\n'
          'read -formal -D SYNTHESIS -D ECOS_RVFI_CHECK '+' '.join(map(str,files))+
          '\nprep -top csr_core_formal -flatten\n[files]\n'+'\n'.join(map(str,[*files,macros]))+'\n')


def main():
    files,macros=inputs();cfg=OUT/'prove.sby'
    write(cfg,configuration(files,macros));env=dict(os.environ,PATH=str(TOOLS)+':'+os.environ['PATH'])
    with cfg.with_suffix('.run.log').open('w') as log:
        run=subprocess.run(['sby','-f',cfg],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
    job=cfg.with_suffix('');status=(job/'status').read_text().split()[0]
    result=dict(status=status,returncode=run.returncode,config_sha256=sha(cfg),log_sha256=sha(job/'logfile.txt'),
                sources={str(p):sha(p) for p in [*files,macros,PROPERTIES,Path(__file__)]})
    model=job/'model/design_smt2.smt2'
    if model.exists():result['model_sha256']=sha(model)
    (OUT/'results.json').write_text(json.dumps(result,indent=2)+'\n');print('MACHINE_CONTROL',status,flush=True)
    assert status=='PASS' and run.returncode==0


if __name__=='__main__':main()
