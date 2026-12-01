#!/usr/bin/env python3
"""Reuse the independent scoreboard for expensive maximum-field boundaries."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import tool

import hashlib,json,os,pathlib,shutil,subprocess
P=pathlib.Path(__file__).resolve().parents[1];OUT=P/'build';OUT.mkdir(exist_ok=True)
source=(P/'sim/ip_tb.sv').read_text()
start=source.index('    initial begin\n        logic[127:0] rx;')
end=source.index('    initial begin #10000000000;',start)
main='''    initial begin
        logic[127:0] rx;
        #2000;@(negedge clk);#0.002;resetn=1;monitor=1;wait_fast();
        apb(REGS_BASE+28,0,0,0,0,value);if(value!==32'h00028008)$fatal(1,"MAX_CS_CAP");
        expected_chip=7;header_bits=40;dummy_bits=255;expected_opcode='h0c;
        configure(32'hff0c07,255,7);
        write_reg(12,32'h0005ffff);wait_fast();
        mapped('h01000600);mapped('h01000604);mapped('h01000600);
        generic_command(128,3,1,255,7);
        expected_chip=7;header_bits=32;dummy_bits=8;expected_opcode='h0b;
        configure(32'h80b05,0,7);write_reg(12,32'h00050100);wait_fast();
        mapped('h600);mapped('h604);mapped('h700);
        $display("BOUNDARY_PERF cs_high=5 random_cycles=%0d",last_access_cycles);
        write_reg(12,32'h00ff0100);wait_fast();
        mapped('h604);mapped('h600);
        $display("BOUNDARY_PASS mapped=%0d commands=%0d max_cs=8 max_div=255 max_dummy=255 cs_high=5,255",mapped_reads,commands);
        $finish;
    end
'''
text=source[:start]+main+source[end:];tb=OUT/'boundaries_tb.sv';tb.write_text(text)
iv=os.environ.get('IVERILOG',tool('iverilog', 'IVERILOG'));vvp=os.environ.get('VVP',str(pathlib.Path(iv).with_name('vvp')))
cmd=[iv,'-g2012','-s','ip_tb','-Pip_tb.NCS=8','-o',str(OUT/'boundaries.vvp'),str(tb),*map(str,sorted((P/'rtl').glob('*.sv')))]
r=subprocess.run(cmd,capture_output=True,text=True);(OUT/'boundaries-compile.log').write_text(r.stdout+r.stderr);assert r.returncode==0,r.stderr
r=subprocess.run([vvp,str(OUT/'boundaries.vvp')],cwd=OUT,capture_output=True,text=True,timeout=180);(OUT/'boundaries.log').write_text(r.stdout+r.stderr)
assert r.returncode==0 and 'BOUNDARY_PASS' in r.stdout,r.stdout[-3000:]
(OUT/'boundaries.json').write_text(json.dumps({'files':{str(p.relative_to(P)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [*sorted((P/'rtl').glob('*.sv')),tb,pathlib.Path(__file__)]},'result':r.stdout},indent=2)+'\n')
print(r.stdout)
