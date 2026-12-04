#!/usr/bin/env python3
"""Separate GPIO data and direction-switch timing using untouched N55 libraries."""
import concurrent.futures,json,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'sim/rv32'))
from chip_sta import IOVIEWS,CORNER_CONFIG
from common import ROOT,IP,run,sha,tool
sys.path.insert(0,str(ROOT/'tools'))
from project_env import io_lib_dir
OUT=ROOT/'build/gpio/pad_timing'
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    net=OUT/'pad.v'
    net.write_text("module pad_top(input clk,data,enable,output sense,inout pad); P65_1233_PBMUX u(.I(data),.OE(enable),.C(sense),.PAD(pad),.IE(1'b1),.CS(1'b1),.OD(1'b0),.DS0(1'b0),.DS1(1'b1),.PU(1'b0),.PD(1'b0)); endmodule\n")
    libs={c:io_lib_dir()/f'ICSIOA_N55_3P3_{v}.lib' for c,v in IOVIEWS.items()}
    inputs=[CORNER_CONFIG,Path(__file__).resolve(),ROOT/'sim/rv32/chip_sta.py',IP/'eval/common.py',ROOT/'tools/project_env.py',ROOT/'rtl/gpio_pad.sv',net,*libs.values()]
    before={str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p):sha(p) for p in inputs}
    def case(x):
        corner,load,slew,mode=x;name=f'{corner}_{load:g}_{slew:g}_{mode}';tcl=OUT/(name+'.tcl')
        constraints='set_case_analysis 1 [get_ports enable]' if mode=='data' else ''
        src='data' if mode=='data' else 'enable'
        tcl.write_text(f'''read_liberty {{{libs[corner]}}}
read_verilog {{{net}}}
link_design pad_top
create_clock -name SYS -period 1000 [get_ports clk]
set_input_delay 0 -clock SYS [get_ports {{data enable pad}}]
set_input_transition {slew} [get_ports {{data enable pad}}]
set_output_delay 0 -clock SYS [get_ports {{pad sense}}]
set_load {load} [get_ports pad]
set_load 0.05 [get_ports sense]
{constraints}
puts "RISE"
report_checks -from [get_ports {src}] -rise_to [get_ports pad] -group_count 1 -fields {{slew cap}} -digits 6
puts "FALL"
report_checks -from [get_ports {src}] -fall_to [get_ports pad] -group_count 1 -fields {{slew cap}} -digits 6
puts "RULES"
report_check_types -all_violators -digits 6
exit
''')
        log=run([tool('sta','OPENSTA'),'-exit',tcl],tcl.with_suffix('.log'))
        assert 'Error:' not in log,name
        arcs=[]
        for block in [log.split('RISE\n')[1].split('FALL\n')[0],log.split('FALL\n')[1].split('RULES\n')[0]]:
            m=re.search(r'^\s*[\d.]+\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+[\^v] u/PAD ',block,re.M)
            assert m,(name,block)
            arcs.append(dict(transition_ns=float(m[1]),cell_delay_ns=float(m[2])))
        return dict(corner=corner,external_load_pf=load,input_transition_ns=slew,mode=mode,within_load_table=(1.0<=load<=10.0 if mode=='data' else .01<=load<=.5),within_slew_table=(.5<=slew<=5 if mode=='data' else .1<=slew<=1),rise=arcs[0],fall=arcs[1],
                    raw_rule_violations=log.split('RULES\n')[1].count('(VIOLATED)'),tcl_sha256=sha(tcl),log_sha256=sha(tcl.with_suffix('.log')))
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        rows=list(pool.map(case,[(c,l,s,m) for c in libs for l in [.01,.5,1.,5.,10.] for s in [.1,.5,1.] for m in ['data','direction']]))
    assert before=={str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p):sha(p) for p in inputs}
    data=[r for r in rows if r['mode']=='data' and r['external_load_pf']==5.]
    assert all(r['raw_rule_violations']==0 for r in data)
    direction=[r for r in rows if r['mode']=='direction' and r['within_load_table'] and r['within_slew_table']]
    assert all(r['raw_rule_violations']==0 for r in direction)
    summary=dict(data_5pf_max_delay_ns=max(a['cell_delay_ns'] for r in data for a in [r['rise'],r['fall']]),
                 data_5pf_max_slew_ns=max(a['transition_ns'] for r in data for a in [r['rise'],r['fall']]),
                 direction_05pf_max_slew_ns=max(a['transition_ns'] for r in direction if r['external_load_pf']==.5 for a in [r['rise'],r['fall']]),
                 direction_05pf_max_delay_ns=max(a['cell_delay_ns'] for r in rows if r['mode']=='direction' and r['external_load_pf']==.5 for a in [r['rise'],r['fall']]))
    (OUT/'results.json').write_text(json.dumps(dict(status='PASS_CHARACTERIZATION',inputs=before,views=rows,summary=summary,
        scope='Isolated digital timing model characterization; OE=1 is only for steady output mode. Selected IO corners only; dynamic OE checked within its characterized load/slew range. No model patch, transition waiver or physical signoff.'),indent=2)+'\n')
    print('GPIO_PAD_CHARACTERIZATION',json.dumps(summary),flush=True)
if __name__=='__main__':main()
