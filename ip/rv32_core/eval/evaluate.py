#!/usr/bin/env python3
"""Development PPA: fixed CPU boundary, same CX55 libraries and IO budgets."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import std_lib_dir, tool

import hashlib
import json
import copy
from pathlib import Path
import re
import subprocess

ROOT=Path(__file__).resolve().parents[3]
OUT=ROOT/'build/rv32_core/eval'
LIBDIR=Path(str(std_lib_dir()))
TT=LIBDIR/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib'
STA=tool('sta', 'OPENSTA')


def run(cmd, log):
    r=subprocess.run(list(map(str,cmd)),cwd=ROOT,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=900)
    log.write_text(r.stdout)
    if r.returncode or re.search(r'(^|\n)Error:',r.stdout):
        raise RuntimeError(str(log)+'\n'+r.stdout[-2000:])
    return r.stdout


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    sources=sorted((ROOT/'ip/rv32_core/rtl').glob('*.sv'))+[ROOT/'ip/rv32_core/eval/core_synth.sv']
    source_hashes={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
    (OUT/'abc.constr').write_text('set_driving_cell BUFX2H7R\nset_load 15\n')
    (OUT/'synth.ys').write_text('\n'.join([
        'read_verilog -sv '+' '.join(map(str,sources)),
        'hierarchy -check -top core_synth','synth -top core_synth -flatten -noabc',
        'check -assert','select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*',
        f'dfflibmap -liberty {TT}',f'abc -liberty {TT} -D 4000 -constr {OUT/"abc.constr"}',
        'clean',f'read_liberty -lib -ignore_miss_func {TT}','check -assert',
        f'write_verilog -noattr -simple-lhs {OUT/"netlist.v"}',f'write_json {OUT/"netlist.json"}',
        f'tee -o {OUT/"stats.json"} stat -json -liberty {TT}'])+'\n')
    run(['yosys','-Q','-T','-s',OUT/'synth.ys'],OUT/'synth.log')
    original=json.loads((OUT/'netlist.json').read_text())
    for port in ['d_req_addr']:
        assert original['modules']['core_synth']['ports'][port]['bits'][:2]==['0','0']
    repaired=copy.deepcopy(original)
    sizes={'NOR4X0P5H7R':'NOR4X1P4H7R','NOR4X0P7H7R':'NOR4X1P4H7R',
           'NOR4BX0P5H7R':'NOR4BX1H7R'}
    changed=[]
    for name,cell in repaired['modules']['core_synth']['cells'].items():
        if cell['type'] in sizes:
            old=cell['type'];cell['type']=sizes[old]
            changed.append({'cell':name,'from':old,'to':cell['type']})
    for name,old in original['modules']['core_synth']['cells'].items():
        new=repaired['modules']['core_synth']['cells'][name]
        assert old['connections']==new['connections'] and old['parameters']==new['parameters']
        assert new['type']==sizes.get(old['type'],old['type'])
    assert original['modules']['core_synth']['ports']==repaired['modules']['core_synth']['ports']
    (OUT/'resize_cells.v').write_text('''module resize_cells(input A,B,C,D,output ok);
wire a,b,c,d,e;
NOR4X0P7H7R old_gate(.A(A),.B(B),.C(C),.D(D),.Y(a));
NOR4X1P4H7R new_gate(.A(A),.B(B),.C(C),.D(D),.Y(b));
NOR4X0P5H7R old_small(.A(A),.B(B),.C(C),.D(D),.Y(c));
NOR4BX0P5H7R old_b(.AN(A),.B(B),.C(C),.D(D),.Y(d));
NOR4BX1H7R new_b(.AN(A),.B(B),.C(C),.D(D),.Y(e));
assign ok=(a==b)&&(b==c)&&(d==e);
endmodule
''')
    proof=run(['yosys','-Q','-T','-p',f'read_liberty -ignore_miss_func {TT}; read_verilog {OUT/"resize_cells.v"}; hierarchy -top resize_cells; proc; flatten; opt; sat -verify -prove ok 1'],OUT/'resize_proof.log')
    assert 'SUCCESS' in proof
    (OUT/'repaired.json').write_text(json.dumps(repaired))
    (OUT/'resize_audit.json').write_text(json.dumps({'pin_connections_unchanged':True,'cell_functions_proven':True,'resized':changed},indent=2)+'\n')
    (OUT/'resize.ys').write_text(f'read_json {OUT/"repaired.json"}\nhierarchy -check -top core_synth\ncheck -assert\nwrite_verilog -noattr -simple-lhs {OUT/"netlist.v"}\ntee -o {OUT/"repaired_stats.json"} stat -json -liberty {TT}\n')
    run(['yosys','-Q','-T','-s',OUT/'resize.ys'],OUT/'resize.log')
    results=[]
    for lib in sorted(LIBDIR.glob('*nldm.lib')):
        corner=lib.stem.removeprefix('ics55_LLSC_H7CR_').removesuffix('_nldm')
        tcl=OUT/(corner+'.tcl')
        # 10 ns is a reference period; setup slack gives the corresponding path
        # delay under these IO budgets. No false/multicycle paths are introduced.
        tcl.write_text('\n'.join([
            f'read_liberty {{{lib}}}',f'read_verilog {{{OUT/"netlist.v"}}}','link_design core_synth',
            'create_clock -name SYS -period 10 [get_ports clk]',
            'set_clock_transition 0.05 [get_clocks SYS]',
            'set_clock_uncertainty -setup 0.10 [get_clocks SYS]',
            'set_clock_uncertainty -hold 0.05 [get_clocks SYS]',
            'set ins [get_ports {reset irq_external irq_timer irq_software i_req_ready i_rsp_valid i_rsp_data* i_rsp_error d_req_ready d_rsp_valid d_rsp_data* d_rsp_error}]',
            'set_driving_cell -lib_cell BUFX2H7R $ins',
            'set_input_delay -clock SYS -max 0.50 $ins',
            'set_input_delay -clock SYS -min 0.10 $ins',
            'set_output_delay -clock SYS -max 0.50 [all_outputs]',
            'set_output_delay -clock SYS -min 0.10 [all_outputs]',
            'set_load 0.015 [all_outputs]',
            'puts "CHECK_SETUP"','check_setup -verbose',
            'puts "SETUP"','report_checks -path_delay max -group_count 10 -digits 4',
            'puts "HOLD"','report_checks -path_delay min -group_count 5 -digits 4',
            'puts "RULES"','report_check_types -all_violators -digits 4',
            'puts "UNCONSTRAINED"','report_checks -unconstrained -group_count 3','exit'])+'\n')
        log=run([STA,'-exit',tcl],tcl.with_suffix('.log'))
        row={'corner':corner}
        for key,end in [('SETUP','HOLD'),('HOLD','RULES')]:
            block=log.split(key+'\n')[-1].split(end+'\n')[0]
            slacks=[float(s) for s in re.findall(r'(-?\d+\.\d+)\s+slack \(',block)]
            if not slacks:raise RuntimeError('missing paths')
            row[key.lower()+'_ns']=min(slacks)
        row['rule_violations']=log.split('RULES\n')[-1].split('UNCONSTRAINED\n')[0].count('(VIOLATED)')
        row['warnings']=[s for s in log.splitlines() if 'Warning:' in s]
        endpoints=log.split('CHECK_SETUP\n')[-1].split('SETUP\n')[0].split('unconstrained endpoints.\n')[-1].strip().splitlines()
        assert {s.strip() for s in endpoints}=={'d_req_addr[0]','d_req_addr[1]'}
        assert row['warnings']==['Warning: There are 2 unconstrained endpoints.']
        row['unconstrained_audited']=True
        row['setup_only_period_ns']=10-row['setup_ns']
        results.append(row)
        print('CORE_STA',row,flush=True)
    assert source_hashes=={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}, 'RTL changed during evaluation'
    (OUT/'results.json').write_text(json.dumps({'sources':source_hashes,'views':results},indent=2)+'\n')
    assert all(r['setup_ns']>=0 and r['hold_ns']>=0 and r['rule_violations']==0 for r in results)


if __name__=='__main__':main()
