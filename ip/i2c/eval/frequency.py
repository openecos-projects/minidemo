#!/usr/bin/env python3
"""Measure both final repaired mappings at identical PCLK periods, without remapping."""
import json,re
from common import ROOT,IP,sha,run,tool,snapshot,std_lib_dir,top

def main():
    out=ROOT/'build/i2c/frequency';out.mkdir(parents=True,exist_ok=True)
    inputs={str(p.relative_to(ROOT)):sha(p) for p in [IP/'eval/frequency.py',IP/'eval/common.py',IP/'constraints/core.sdc']}
    rows=[]
    for variant in ['original','optimized']:
        base=ROOT/'build/i2c/eval'/(variant+'_closed')
        result=json.loads((base/'results.json').read_text())
        assert result['sources']==snapshot(variant)
        assert sha(base/'mapped.v')==result['netlist_sha256']
        for p in [base/'results.json',base/'mapped.v']:inputs[str(p.relative_to(ROOT))]=sha(p)
        for period in [5.0,2.7,2.65,2.6]:
            for lib in sorted(std_lib_dir().glob('ics55_LLSC_H7CR_*_nldm.lib')):
                assert sha(lib)==result['libs'][lib.name]
                tcl=out/f'{variant}_{period}_{lib.stem}.tcl'
                tcl.write_text(f'read_liberty {{{lib}}}\nread_verilog {{{base}/mapped.v}}\nlink_design {top(variant)}\n'
                    f'set PERIOD {period}\nsource {{{IP}/constraints/core.sdc}}\n'
                    'puts "SETUP"\nreport_checks -path_delay max -digits 4\n'
                    'puts "HOLD"\nreport_checks -path_delay min -digits 4\n'
                    'puts "RULES"\nreport_check_types -all_violators -digits 4\nexit\n')
                log=run([tool('sta','OPENSTA'),'-exit',tcl],tcl.with_suffix('.log'))
                assert 'Error:' not in log
                def slack(part):return min(map(float,re.findall(r'(-?\d+\.\d+)\s+slack \(',part)))
                setup=slack(log.split('SETUP\n')[1].split('HOLD\n')[0])
                hold=slack(log.split('HOLD\n')[1].split('RULES\n')[0])
                violations=log.split('RULES\n')[1].count('(VIOLATED)')
                rows.append(dict(variant=variant,period_ns=period,corner=lib.stem,setup_ns=setup,hold_ns=hold,
                    rule_violations=violations,closed=setup>=0 and hold>=0 and violations==0,
                    config=str(tcl.relative_to(ROOT)),config_sha256=sha(tcl),log_sha256=sha(tcl.with_suffix('.log'))))
    assert all(sha(ROOT/p)==h for p,h in inputs.items())
    for v,p in [('original',2.7),('optimized',2.65)]:
        assert all(r['closed'] for r in rows if r['variant']==v and r['period_ns']==p)
    assert any(not r['closed'] for r in rows if r['variant']=='optimized' and r['period_ns']==2.6)
    (out/'results.json').write_text(json.dumps(dict(inputs=inputs,views=rows,scope='Pre-layout setup boundary; no routed parasitics or clock skew.'),indent=2)+'\n')
    for v in ['original','optimized']:
        for p in [5.0,2.7,2.65,2.6]:
            view=[r for r in rows if r['variant']==v and r['period_ns']==p]
            print('I2C_FREQUENCY',v,p,'setup_ns',min(r['setup_ns'] for r in view),'closed',all(r['closed'] for r in view))

if __name__=='__main__':main()
