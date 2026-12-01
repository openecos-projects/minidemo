#!/usr/bin/env python3
"""Check actual TX bit widths across 16-bit counter carry boundaries."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import tool

import hashlib,json,pathlib,subprocess
P=pathlib.Path(__file__).resolve().parents[1];O=P/'build';source=(P/'sim/uart_tb.sv').read_text()
a=source.index('    initial begin\n        reg[7:0] l,d,v,status;');b=source.index('    initial begin #100000000;',a)
main='''    initial begin
        integer div;
        realtime started,ended;
        for(int i=0;i<13;i++)begin
            case(i)
            0:div=1;1:div=2;2:div=3;3:div=15;4:div=16;5:div=17;
            6:div=255;7:div=256;8:div=257;9:div=4095;10:div=4096;11:div=65534;default:div=65535;
            endcase
            reset_uart();configure(3,div);write_reg(0,8'hff);
            @(negedge tx);started=$realtime;@(posedge tx);ended=$realtime;
            if(ended-started!=bit_time(div))$fatal(1,"DIVISOR_WIDTH div=%0d got=%0.3f want=%0.3f",div,ended-started,bit_time(div));
            $display("DIVISOR_OK div=%0d width_ns=%0.3f",div,ended-started);
        end
        $display("DIVISOR_PASS cases=13 max=65535");$finish;
    end
'''
tb=O/'divisor_tb.sv';tb.write_text(source[:a]+main+source[b:])
files=[p for p in sorted((P/'rtl').glob('*')) if p.name not in ('uart_defines.v','uart_apb.v')]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();snapshot={str(p):sha(p) for p in [*files,P/'sim/uart_tb.sv',tb,pathlib.Path(__file__)]}
iv=tool('iverilog', 'IVERILOG');r=subprocess.run([iv,'-g2012','-s','uart_tb','-I'+str(P/'rtl'),'-o',str(O/'divisor.vvp'),str(tb),*map(str,files)],capture_output=True,text=True);assert not r.returncode,r.stderr
r=subprocess.run([iv.replace('iverilog','vvp'),str(O/'divisor.vvp')],capture_output=True,text=True,timeout=180);log=r.stdout+r.stderr;(O/'divisor.log').write_text(log)
assert not r.returncode and 'DIVISOR_PASS cases=13' in log,log[-3000:]
assert snapshot=={n:sha(pathlib.Path(n)) for n in snapshot}
(O/'divisor_results.json').write_text(json.dumps({'files':snapshot,'result':'PASS','log':log},indent=2)+'\n');print(log)
