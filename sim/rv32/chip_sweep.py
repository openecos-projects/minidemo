#!/usr/bin/env python3
"""Sweep package timing with fixed Flash/board delay and all matched PVT views."""
import argparse,concurrent.futures,hashlib,json,re,subprocess
from pathlib import Path
from chip_sta import ROOT,CHIP,PAIRS,STA


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--periods',type=float,nargs='+',default=[10.,8.333333,8.,6.666667])
    parser.add_argument('--input-delay',type=float,default=8.1)
    args=parser.parse_args();assert all(p>0 for p in args.periods) and args.input_delay>=0
    out=ROOT/'build/rv32_chip/frequency';out.mkdir(parents=True,exist_ok=True)
    reference=json.loads((CHIP/'sta_results.json').read_text())
    assert sha(CHIP/'chip.v')==reference['synthesis']['netlist_sha256']
    assert sha(ROOT/'backend/rv32/chip_sta.sdc')==reference['constraints_sha256']
    for name,digest in reference['synthesis']['soc_sta']['synthesis']['sources'].items():assert sha(ROOT/name)==digest,name
    for name,digest in reference['synthesis']['inputs'].items():assert sha(Path(name))==digest,name
    inputs=[Path(__file__).resolve(),ROOT/'sim/rv32/chip_sta.py',CHIP/'sta_results.json',CHIP/'chip.v',ROOT/'backend/rv32/chip_sta.sdc']
    for corner in PAIRS:
        path=CHIP/(corner+'.tcl');inputs.append(path)
        inputs.extend(Path(p) for p in re.findall(r'^read_liberty \{([^}]+)\}',path.read_text(),re.M))
    hashes={str(p):sha(p) for p in inputs}
    def run(args_):
        corner,period=args_;text=(CHIP/(corner+'.tcl')).read_text()
        boundary=f'source {{{ROOT/"backend/rv32/chip_sta.sdc"}}}\n';assert text.count(boundary)==1
        text=text.replace(boundary,f'set SYS_PERIOD_NS {period}\n'+boundary+
            f'set_input_delay {args.input_delay} -max -clock SPI_SCK -clock_fall [get_ports spi_miso]\n')
        tcl=out/f'{corner}_{period:g}.tcl';tcl.write_text(text)
        process=subprocess.run([STA,'-exit',str(tcl)],cwd=ROOT,text=True,capture_output=True,timeout=240)
        log=process.stdout+process.stderr;path=tcl.with_suffix('.log');path.write_text(log)
        assert process.returncode==0 and not re.search(r'(^|\n)Error:',log),str(path)
        row={'corner':corner,'period_ns':period,'flash_input_delay_ns':args.input_delay}
        for key,end in [('SETUP','HOLD'),('HOLD','RULES')]:
            block=log.split(key+'\n')[-1].split(end+'\n')[0]
            paths=[]
            for part in block.split('Startpoint:')[1:]:
                match=re.search(r'(-?\d+\.\d+)\s+slack \(',part)
                if match:paths.append((float(match[1]),'Startpoint:'+part))
            assert paths;paths.sort();row[key.lower()+'_ns']=paths[0][0]
            if key=='SETUP':row['limiting_path']=paths[0][1]
        rules=log.split('RULES\n')[-1].split('UNCONSTRAINED\n')[0]
        row['rule_violations_raw']=rules.count('(VIOLATED)')
        gpio_slew=[]
        for line_text in rules.splitlines():
            match=re.match(r'(gpio_pads\[\d+\]\.u_gpio_pad\.u_pad/PAD)\s+([\d.]+)\s+([\d.]+)\s+(-?[\d.]+) \(VIOLATED\)',line_text)
            if match:gpio_slew.append({'pin':match[1],'limit_ns':float(match[2]),'transition_ns':float(match[3])})
        assert len(gpio_slew)==8 and all(v['transition_ns']<=250.0 for v in gpio_slew),gpio_slew
        row['gpio_pad_slew_exceptions']=gpio_slew
        row['rule_violations']=row['rule_violations_raw']-len(gpio_slew)
        block=log.split('CHECK_SETUP\n')[-1].split('SETUP\n')[0]
        endpoints={v.strip() for v in block.split('unconstrained endpoints.\n')[-1].strip().splitlines()}
        assert endpoints==set(reference['endpoint_audit'])
        warnings={v for v in log.splitlines() if 'Warning:' in v}
        assert warnings=={'Warning: There is 1 output port missing set_output_delay.',f'Warning: There are {len(endpoints)} unconstrained endpoints.'}
        row.update(unconstrained_audited=True,config_sha256=sha(tcl),log_sha256=sha(path))
        row['closed']=row['setup_ns']>=0 and row['hold_ns']>=0 and row['rule_violations']==0
        print('CHIP_FREQUENCY',json.dumps({k:v for k,v in row.items() if k!='limiting_path'}),flush=True);return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        rows=list(pool.map(run,[(c,p) for p in args.periods for c in PAIRS]))
    assert hashes=={str(p):sha(p) for p in inputs}, 'STA inputs changed'
    (out/'results.json').write_text(json.dumps({'inputs':hashes,'views':rows,
        'opensta':subprocess.check_output([STA,'-version'],text=True).strip(),
        'scope':'frequency exploration; closed=false is a measured timing failure; pre-layout electrical tree only; no CTS/SPEF/OCV signoff'},indent=2)+'\n')


if __name__=='__main__':main()
