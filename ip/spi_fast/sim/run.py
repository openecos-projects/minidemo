#!/usr/bin/env python3
"""Strict N25Q RTL/CX55 regression, reset sweeps and detector negative controls."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import tool

import concurrent.futures,hashlib,json,re,shutil,subprocess,sys
from pathlib import Path
from image import create_data
ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/spi_fast/acceptance'
RTL=ROOT/'ip/spi_fast/rtl/spi_flash.v';TB=ROOT/'ip/spi_fast/sim/flash_tb.sv';MODEL=ROOT/'sim/vendor/n25q'
sys.path.insert(0,str(ROOT/'ip/rv32_core/eval'))
from evaluate import TT
IVL=tool('iverilog', 'IVERILOG')
VVP=str(Path(IVL).with_name('vvp'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def command(args,log,cwd=ROOT):
    run=subprocess.run(list(map(str,args)),cwd=cwd,text=True,capture_output=True,timeout=600)
    text=run.stdout+run.stderr;log.write_text(text)
    assert run.returncode==0,(log,text[-2000:]);return text


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    inputs=[RTL,TB,Path(__file__).resolve(),Path(__file__).with_name('image.py'),TT,ROOT/'ip/rv32_core/eval/evaluate.py',MODEL/'SHA256SUMS']
    inputs+=sorted(p for p in MODEL.rglob('*') if p.is_file())
    snapshot={str(p):sha(p) for p in inputs}
    command(['sha256sum','-c',MODEL/'SHA256SUMS'],OUT/'vendor_hashes.log')
    create_data(OUT);shutil.copyfile(MODEL/'sfdp.vmf',OUT/'sfdp.vmf')
    script=OUT/'synth.ys';script.write_text('\n'.join([
        f'read_verilog -sv {RTL}','hierarchy -check -top spi_flash','synth -top spi_flash -flatten -noabc',
        'check -assert','select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*',f'dfflibmap -liberty {TT}',
        f'abc -liberty {TT} -D 4000','clean',f'read_liberty -lib -ignore_miss_func {TT}','check -assert',
        f'write_verilog -noattr {OUT/"mapped.v"}'])+'\n')
    command(['yosys','-Q','-T','-s',script],OUT/'synth.log')
    command(['yosys','-Q','-T','-p',f'read_liberty -ignore_miss_func {TT}; write_verilog -noattr {OUT/"cells.v"}'],OUT/'models.log')
    compilations=[]
    def compile_(name,gate=False,fault=0):
        args=[IVL,'-g2012','-s','flash_tb','-I'+str(MODEL),f'-Pflash_tb.FAULT={fault}','-o',OUT/(name+'.vvp')]
        if gate:args+=['-DGATE_NETLIST','-Pflash_tb.GATE=1']
        args+=[TB,OUT/'mapped.v' if gate else RTL]
        if gate:args+=[OUT/'cells.v']
        args+=[MODEL/'code/N25Qxxx.v']
        command(args,OUT/(name+'_compile.log'))
        compilations.append({'binary':name,'gate':gate,'fault':fault,'command':list(map(str,args)),'binary_sha256':sha(OUT/(name+'.vvp'))})
    compile_('rtl');compile_('gate',gate=True)
    cases=[]
    for half in [10000,5000,4167,4000,3333,2778,2315]:
        for seed in [20261124,0x13579bdf]:cases.append((f'rtl_data_{half}_{seed}','rtl',half,5000,0,seed,None))
    for half in [5000,3333,2315]:
        for binary in ['rtl','gate']:
            cases.append((f'{binary}_reset_{half}',binary,half,5000,1,20261124,None))
            if binary=='gate':cases.append((f'gate_data_{half}',binary,half,5000,0,20261124,None))
    for half,delay in [(5000,8100),(3333,8100),(3333,11500),(2315,7000)]:
        for binary in ['rtl','gate']:cases.append((f'{binary}_late_{half}_{delay}',binary,half,delay,0,20261124,None))
    for fault,detector in [(1,'PIN_OPCODE'),(2,'APB_DATA'),(3,'PIN_MOSI_SETUP'),(4,'APB_MASTER'),(5,'APB_SERIAL_COUNT')]:
        compile_(f'fault{fault}',fault=fault)
        cases.append((f'negative_{fault}',f'fault{fault}',2315,5000,0,1,detector))
    cases.append(('negative_overspeed','rtl',2273,5000,0,1,'PIN_FREQ'))
    def run(case):
        name,binary,half,delay,scenario,seed,detector=case
        args=[VVP,str(OUT/(binary+'.vvp')),f'+half_ps={half}',f'+tclqv_ps={delay}',f'+scenario={scenario}',f'+seed={seed}','+random_reads=1024']
        result=subprocess.run(args,cwd=OUT,text=True,capture_output=True,timeout=600)
        text=result.stdout+result.stderr;path=OUT/(name+'.log');path.write_text(text)
        match=re.search(r'ACCEPT_PASS .*',text)
        if detector:assert result.returncode!=0 and detector in text,(name,text[-2000:])
        else:
            assert result.returncode==0 and match and not re.search(r'WARNING|ERROR|VIOLATION|FATAL|warning:|error:',text),(name,text[-2000:])
            counters={k:v for k,v in re.findall(r'(\w+)=(\w+)',match[0])}
            assert int(counters['accepted'])==int(counters['completed'])+int(counters['aborted'])
            if scenario:assert counters['resets']=='5248' and counters['reset_sck']=='11'
            else:assert counters['completed']=='2135'
            if scenario and binary=='rtl':assert counters['reset_states']=='7f'
            if binary=='gate':assert counters['states']=='00' and counters['reset_states']=='00'
        row={'name':name,'command':args,'returncode':result.returncode,'expected_detector':detector,
             'summary':match[0] if match else None,'log_sha256':sha(path),'binary_sha256':sha(OUT/(binary+'.vvp'))}
        print('SPI_FAST_CASE_PASS',name,row['summary'] or detector,flush=True);return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:rows=list(pool.map(run,cases))
    assert snapshot=={str(p):sha(p) for p in inputs}
    outputs={str(p):sha(p) for p in [OUT/'mapped.v',OUT/'cells.v',OUT/'data.vmf',OUT/'sfdp.vmf',script,*OUT.glob('*.vvp')]}
    (OUT/'results.json').write_text(json.dumps({'status':'PASS','sources':snapshot,'outputs':outputs,'compilations':compilations,'tests':rows,
        'yosys':subprocess.check_output(['yosys','-V'],text=True).strip(),
        'scope':'strict N25Q protocol/data/reset at pin level; actual CX55 Liberty functions; no SDF; imported vendor model unchanged'},indent=2)+'\n')
    print('SPI_FAST_ACCEPTANCE_PASS cases=',len(rows),flush=True)


if __name__=='__main__':main()
