#!/usr/bin/env python3
"""Identical synthesis and seven-corner STA for original and optimized TIMER."""
import argparse,json,re
from common import ROOT,IP,sources,top,flags,snapshot,sha,run,std_lib_dir,tool,formal_bin
from repair import repair


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--variant',choices=['legacy','reference','optimized'],default='optimized')
    p.add_argument('--tag')
    p.add_argument('--opt',type=int,default=5)
    p.add_argument('--period',type=float,default=20.0)
    p.add_argument('--repair',action='store_true')
    p.add_argument('--hold',type=__import__('pathlib').Path)
    p.add_argument('--resize',type=__import__('pathlib').Path)
    a=p.parse_args()
    out=ROOT/'build/timer/eval'/(a.tag or a.variant);out.mkdir(parents=True,exist_ok=True)
    baseline=snapshot(a.variant);libdir=std_lib_dir();tt=libdir/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib'
    assert tt.is_file(), 'Configure CX55_STD_LIB_DIR'
    (out/'abc.constr').write_text('set_driving_cell BUFX2H7R\nset_load 15\n')
    script=out/'synth.ys'
    frontend='read_verilog -sv -DSYNTHESIS '+' '.join(flags(a.variant)+list(map(str,sources(a.variant))))
    if a.variant=='legacy':
        # Slang elaborates unpacked array ports without modifying the vendor RTL.
        translated=out/'elaborated.v'
        command='read_slang --single-unit --ignore-timing --top ecos_timer -DSYNTHESIS '+' '.join(flags(a.variant)+list(map(str,sources(a.variant))))+f'; write_verilog -noattr -simple-lhs {translated}'
        run([formal_bin()/'yosys','-m','slang','-Q','-T','-p',command],out/'elaborate.log')
        frontend=f'read_verilog {translated}'
    script.write_text('\n'.join([
        frontend,
        ('chparam -set OPT '+str(a.opt if a.variant=='optimized' else 0)+' '+top(a.variant) if a.variant!='legacy' else 'hierarchy -top ecos_timer'), 'hierarchy -check -top '+top(a.variant), 'synth -flatten -noabc -top '+top(a.variant),
        'check -assert','select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*',
        f'dfflibmap -liberty {tt}',f'abc -liberty {tt} -D 1000 -constr {out}/abc.constr',
        'clean',f'read_liberty -lib -ignore_miss_func {tt}','check -assert',
        f'write_verilog -noattr -simple-lhs {out}/mapped.v',f'write_json {out}/mapped.json',
        f'tee -o {out}/stats.json stat -json -liberty {tt}'])+'\n')
    run([tool('yosys'),'-Q','-T','-s',script],out/'synth.log')
    if a.repair:
        raw=json.loads((out/'mapped.json').read_text())
        (out/'raw.json').write_text(json.dumps(raw))
        (out/'raw.v').write_bytes((out/'mapped.v').read_bytes())
        repaired,audit=repair(raw,top(a.variant),tt,json.loads(a.hold.read_text()) if a.hold else None,
                              json.loads(a.resize.read_text()) if a.resize else None)
        (out/'mapped.json').write_text(json.dumps(repaired))
        (out/'buffer_audit.json').write_text(json.dumps(audit,indent=2)+'\n')
        run([tool('yosys'),'-Q','-T','-p',f'read_json {out}/mapped.json; check -assert; write_verilog -noattr -simple-lhs {out}/mapped.v; tee -o {out}/stats.json stat -json -liberty {tt}'],out/'repair.log')
    stats=json.loads((out/'stats.json').read_text())['design'];rows=[]
    for lib in sorted(libdir.glob('ics55_LLSC_H7CR_*_nldm.lib')):
        tcl=out/(lib.stem+'.tcl')
        tcl.write_text(f'read_liberty {{{lib}}}\nread_verilog {{{out}/mapped.v}}\nlink_design {top(a.variant)}\n'
            f'set PERIOD {a.period}\nsource {{{IP}/constraints/core.sdc}}\n'
            'puts "SETUP"\nreport_checks -path_delay max -group_count 4 -digits 4\n'
            'puts "HOLD"\nreport_checks -path_delay min -group_count 4 -digits 4\n'
            'puts "RULES"\nreport_check_types -all_violators -digits 4\n'
            'puts "SHORT"\nreport_checks -path_delay min -slack_max 0.025 -group_count 1000 -endpoint_count 1 -digits 4\nexit\n')
        text=run([tool('sta','OPENSTA'),'-exit',tcl],tcl.with_suffix('.log'))
        assert 'Error:' not in text,text
        setup=[float(v) for v in re.findall(r'(-?\d+\.\d+)\s+slack \(',text.split('SETUP\n')[1].split('HOLD\n')[0])]
        hold=[float(v) for v in re.findall(r'(-?\d+\.\d+)\s+slack \(',text.split('HOLD\n')[1].split('RULES\n')[0])]
        assert setup and hold
        row={'corner':lib.stem,'setup_ns':min(setup),'hold_ns':min(hold),
             'rule_violations':text.split('RULES\n')[1].split('SHORT\n')[0].count('(VIOLATED)'),
             'slew_drivers':sorted(set(re.findall(r'^(g\d+)/Y\s',text.split('RULES\n')[1].split('SHORT\n')[0],re.M))),
             'hold_candidates':sorted(set(re.findall(r'Endpoint: (g\d+)',text.split('SHORT\n')[1])))}
        rows.append(row)
    assert snapshot(a.variant)==baseline
    report={'variant':a.variant,'opt':(a.opt if a.variant=='optimized' else 0),'synth_script_sha256':sha(script),'sources':baseline,'period_ns':a.period,'area_um2':stats['area'],
        'cells':stats['num_cells']-stats['num_cells_by_type'].get('$scopeinfo',0),
        'estimated_setup_period_ns':a.period-min(r['setup_ns'] for r in rows),
        'corners':rows,'netlist_sha256':sha(out/'mapped.v'),
        'libs':{lib.name:sha(lib) for lib in libdir.glob('ics55_LLSC_H7CR_*_nldm.lib')},
        'runner_inputs':{str(p.relative_to(ROOT)):sha(p) for p in [IP/'eval/evaluate.py',IP/'eval/common.py',IP/'eval/repair.py',IP/'eval/close.py']},
        'script_sha256':sha(__file__),'sdc_sha256':sha(IP/'constraints/core.sdc')}
    (out/'results.json').write_text(json.dumps(report,indent=2)+'\n')
    print('TIMER_EVAL',a.tag or a.variant,'area',report['area_um2'],'cells',report['cells'],
          'setup_period_ns',round(report['estimated_setup_period_ns'],4),'hold_ns',min(r['hold_ns'] for r in rows),flush=True)


if __name__=='__main__':main()
