#!/usr/bin/env python3
"""Recheck a SoC frequency with a fixed worst-case external Flash input budget."""
import argparse,concurrent.futures,hashlib,json,re,subprocess
from pathlib import Path
from soc_sta import ROOT,OUT,PAIRS,STA


def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--period',type=float,default=6.666667)
    parser.add_argument('--input-delay',type=float,default=8.1)
    args=parser.parse_args();assert args.period>0 and args.input_delay>=0
    directory=ROOT/'build/rv32_soc/flash_budget';directory.mkdir(parents=True,exist_ok=True)
    manifest=json.loads((OUT/'sta_manifest.json').read_text())
    assert sha(OUT/'soc.v')==manifest['netlist_sha256']
    assert sha(ROOT/'backend/rv32/sta.sdc')==manifest['constraints_sha256']
    for name,digest in manifest['synthesis']['sources'].items():assert sha(ROOT/name)==digest,name
    inputs=[Path(__file__).resolve(),ROOT/'sim/rv32/soc_sta.py',OUT/'sta_manifest.json',OUT/'soc.v',ROOT/'backend/rv32/sta.sdc']
    for corner in PAIRS:
        path=OUT/f'{corner}_{args.period:g}.tcl';inputs.append(path)
        inputs.extend(Path(p) for p in re.findall(r'^read_liberty \{([^}]+)\}',path.read_text(),re.M))
    hashes={str(p):sha(p) for p in inputs}
    def run(corner):
        original=(OUT/f'{corner}_{args.period:g}.tcl').read_text()
        boundary=f'source {{{ROOT/"backend/rv32/sta.sdc"}}}\n';assert original.count(boundary)==1
        command=f'set_input_delay {args.input_delay} -max -clock SPI_SCK -clock_fall [get_ports spi_miso]\n'
        text=original.replace(boundary,boundary+command)
        text=text.replace('puts "HOLD_CANDIDATES"','puts "FLASH_INPUT"\nreport_checks -from [get_ports spi_miso] -path_delay max -group_count 1 -digits 4\nputs "HOLD_CANDIDATES"')
        tcl=directory/(corner+'.tcl');tcl.write_text(text)
        process=subprocess.run([STA,'-exit',str(tcl)],cwd=ROOT,text=True,capture_output=True,timeout=240)
        log=process.stdout+process.stderr;path=directory/(corner+'.log');path.write_text(log)
        assert process.returncode==0 and not re.search(r'(^|\n)Error:',log),str(path)
        row={'corner':corner,'period_ns':args.period,'flash_input_delay_ns':args.input_delay}
        for key,end in [('SETUP','HOLD'),('HOLD','PERIOD'),('FLASH_INPUT','HOLD_CANDIDATES')]:
            block=log.split(key+'\n')[-1].split(end+'\n')[0]
            row[key.lower()+'_ns']=min(float(v) for v in re.findall(r'(-?\d+\.\d+)\s+slack \(',block))
        row['rule_violations']=log.split('RULES\n')[-1].split('UNCONSTRAINED\n')[0].count('(VIOLATED)')
        block=log.split('CHECK_SETUP\n')[-1].split('SETUP\n')[0]
        endpoints={v.strip() for v in block.split('unconstrained endpoints.\n')[-1].strip().splitlines()}
        assert endpoints==set(manifest['unconstrained_endpoint_audit'])
        warnings={v for v in log.splitlines() if 'Warning:' in v}
        assert warnings=={'Warning: There is 1 output port missing set_output_delay.',f'Warning: There are {len(endpoints)} unconstrained endpoints.'}
        row.update(unconstrained_audited=True,config_sha256=sha(tcl),log_sha256=sha(path))
        print('FIXED_FLASH_STA',json.dumps(row),flush=True);return row
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:rows=list(pool.map(run,PAIRS))
    assert hashes=={str(p):sha(p) for p in inputs}, 'STA inputs changed'
    passed=all(r['setup_ns']>=0 and r['hold_ns']>=0 and r['rule_violations']==0 for r in rows)
    (directory/'results.json').write_text(json.dumps({'status':'PASS' if passed else 'FAIL','inputs':hashes,'views':rows,
        'opensta':subprocess.check_output([STA,'-version'],text=True).strip(),
        'scope':'same mapped internal SoC and SDC; fixed max MISO input delay only; no physical extraction or chip-level high-frequency acceptance'},indent=2)+'\n')
    assert passed, 'fixed Flash budget does not close; see results.json'


if __name__=='__main__':main()
