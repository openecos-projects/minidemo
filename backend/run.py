#!/usr/bin/env python3
"""Whole-minidemo CX55 Yosys mapping and OpenSTA constraint evaluation."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[1] / "tools"))
from project_env import std_lib_dir, tool

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
LIBDIR=Path(str(std_lib_dir()))
TT=LIBDIR/'ics55_LLSC_H7CR_typ_tt_1p2_25_nldm.lib'
STA=tool('sta', 'OPENSTA')
OUT=HERE/'out'
def command(cmd,log,timeout=600):
    r=subprocess.run([str(x) for x in cmd],cwd=ROOT,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=timeout)
    log.write_text(r.stdout)
    if r.returncode or re.search(r'(^|\n)Error:',r.stdout):
        raise RuntimeError(f'{cmd[0]} failed; {log}\n{r.stdout[-2500:]}')
    return r.stdout
def yosys(lines,out,tag):
    script=out/(tag+'.ys');script.write_text('\n'.join(lines)+'\n')
    return command(['yosys','-Q','-T','-s',script],out/(tag+'.log'))
def synth(period):
    out=OUT/'synth';out.mkdir(parents=True,exist_ok=True)
    (out/'abc.constr').write_text('set_driving_cell BUFX2H7R\nset_load 15\n')
    sources=['rtl/vendor/ysyx_25010028.v','rtl/spi_fast/spi_flash.v',
             *[str(p.relative_to(ROOT)) for p in sorted((ROOT/'ip/uart/rtl').glob('*.v'))
               if p.name!='uart_defines.v'], 'rtl/minidemo.sv']
    yosys([
        'read_verilog -sv -Irtl/include -Iip/uart/rtl '+' '.join(sources),
        'hierarchy -check -top minidemo',
        'synth -top minidemo -flatten -noabc',
        'check -assert','select -assert-none t:$dlatch t:$adlatch t:$_DLATCH_*',
        f'dfflibmap -liberty {TT}',
        f'abc -liberty {TT} -D {round(period*1000)} -constr {out/"abc.constr"}',
        'clean',f'read_liberty -lib -ignore_miss_func {TT}','check -assert',
        f'write_verilog -noattr {out/"raw.v"}',f'write_json {out/"raw.json"}',
    ],out,'synth')
    d=json.loads((out/'raw.json').read_text());m=d['modules']['minidemo'];cells=m['cells']
    hooks={
        'u_spi_miso_sample':'flash_controller.miso_sample',
        'u_uart_rx_meta':'uart.Uregs.i_uart_sync_flops.flop_0',
        'u_uart_rx_sync':'uart.Uregs.i_uart_sync_flops.sync_dat_o',
    }
    bindings={}
    for stable,signal in hooks.items():
        bits=m['netnames'][signal]['bits']
        matches=[n for n,c in cells.items() if c['type'].startswith('DFF') and c['connections'].get('Q')==bits]
        assert len(matches)==1,(signal,matches)
        original=matches[0];cells[stable]=cells.pop(original)
        bindings[stable]={'signal':signal,'original_cell':original}
    (out/'bound.json').write_text(json.dumps(d))
    yosys([f'read_json {out/"bound.json"}','hierarchy -check -top minidemo','check -assert',
           f'tee -o {out/"stats.json"} stat -json -liberty {TT} -top minidemo',
           f'write_verilog -noattr {out/"minidemo.v"}',
           f'write_json {out/"minidemo.json"}'],out,'bind')
    (out/'bindings.json').write_text(json.dumps(bindings,indent=2)+'\n')
    files=[ROOT/s for s in sources]+[ROOT/'ip/uart/rtl/uart_defines.v',ROOT/'rtl/include/soc_define.sv']
    (out/'manifest.json').write_text(json.dumps({'period_ns':period,'liberty':str(TT),
        'sources':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}},indent=2)+'\n')
    print('Synthesis complete',out,flush=True)

def sta_case(netlist,lib,period,mode='sta',outbase=None):
    corner=lib.stem.removeprefix('ics55_LLSC_H7CR_').removesuffix('_nldm')
    out=(outbase or OUT/mode)/f'{corner}_p{period:g}'
    out.mkdir(parents=True,exist_ok=True)
    reports={
        'SETUP':'report_checks -path_delay max -group_count 8 -digits 4',
        'HOLD':'report_checks -path_delay min -group_count 8 -digits 4',
        'REG_SETUP':'report_checks -from [all_registers -cells] -to [all_registers -cells] -path_delay max -group_count 5 -digits 4',
        'REG_HOLD':'report_checks -from [all_registers -cells] -to [all_registers -cells] -path_delay min -group_count 5 -digits 4',
        'MISO_SETUP':'report_checks -from [get_ports spi_miso] -path_delay max -group_count 1 -digits 4',
        'MISO_HOLD':'report_checks -from [get_ports spi_miso] -path_delay min -group_count 1 -digits 4',
        'SPI_SETUP':'report_checks -to [get_ports {spi_mosi spi_cs_n}] -path_delay max -group_count 2 -digits 4',
        'SPI_HOLD':'report_checks -to [get_ports {spi_mosi spi_cs_n}] -path_delay min -group_count 2 -digits 4',
        'RESET_SETUP':'report_checks -from [get_ports reset] -path_delay max -group_count 3 -digits 4',
        'RESET_HOLD':'report_checks -from [get_ports reset] -path_delay min -group_count 3 -digits 4',
        'SYNC':'report_checks -from [get_pins u_uart_rx_meta/Q] -to [get_pins u_uart_rx_sync/D] -path_delay max -digits 4',
        'CHECK_SETUP':'check_setup -verbose',
        'RULES':'report_check_types -all_violators -digits 4',
        'UNCONSTRAINED':'report_checks -unconstrained -group_count 10 -digits 4',
    }
    lines=[f'read_liberty {{{lib}}}',f'read_verilog {{{netlist}}}','link_design minidemo',
           f'set SYS_PERIOD_NS {period}',f'set CONSTRAINT_DIR {{{HERE/"constraints"}}}',
           f'source {{{HERE/"constraints"/(mode+".sdc")}}}',
           'report_clock_properties [all_clocks]']
    for k,v in reports.items():lines.extend([f'puts "### {k}"',v])
    lines+=['exit'];script=out/'run.tcl';script.write_text('\n'.join(lines)+'\n')
    log=command([STA,'-exit',script],out/'sta.log',180)
    blocks={}
    for k in reports:
        block=log.split('### '+k+'\n',1)[-1].split('### ',1)[0]
        slacks=[float(v) for v in re.findall(r'(-?\d+\.\d+)\s+slack \(',block)]
        blocks[k]={'worst_slack_ns':min(slacks) if slacks else None}
        pts=re.search(r'Startpoint: ([^\n]+).*?Endpoint: ([^\n]+)',block,re.S)
        if pts:
            blocks[k]['startpoint']=pts[1].splitlines()[0]
            blocks[k]['endpoint']=pts[2].splitlines()[0]
    rules=log.split('### RULES\n')[-1].split('### ')[0]
    row={'corner':corner,'period_ns':period,'sys_mhz':1000/period,'sck_mhz':500/period,
         'netlist_sha256':hashlib.sha256(netlist.read_bytes()).hexdigest(),'checks':blocks,
         'constraint_sha256':hashlib.sha256((HERE/'constraints'/(mode+'.sdc')).read_bytes()).hexdigest(),
         'rule_violations':len(re.findall(r'\(VIOLATED\)',rules)),
         'warnings':[s for s in log.splitlines() if 'Warning:' in s]}
    (out/'summary.json').write_text(json.dumps(row,indent=2)+'\n')
    print(corner,period,'setup',blocks['SETUP']['worst_slack_ns'],'hold',blocks['HOLD']['worst_slack_ns'],'rules',row['rule_violations'],flush=True)
    return row
def main():
    global STA
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--synth',action='store_true')
    p.add_argument('--periods',default='10')
    p.add_argument('--map-period',type=float,default=10.0)
    p.add_argument('--sta',default=STA)
    p.add_argument('--netlist',type=Path,default=OUT/'synth/minidemo.v')
    p.add_argument('--corners',default='typ_tt_1p2_25')
    p.add_argument('--mode',choices=['synthesis','sta'],default='sta')
    p.add_argument('--out',type=Path)
    a=p.parse_args();STA=a.sta
    if a.synth:synth(a.map_period)
    rows=[]
    for corner in a.corners.split(','):
        lib=LIBDIR/f'ics55_LLSC_H7CR_{corner}_nldm.lib'
        for period in a.periods.split(','):
            rows.append(sta_case(a.netlist.resolve(),lib,float(period),a.mode,a.out))
    dest=a.out or OUT/a.mode;dest.mkdir(parents=True,exist_ok=True)
    (dest/'summary.json').write_text(json.dumps(rows,indent=2)+'\n')
if __name__=='__main__':main()
