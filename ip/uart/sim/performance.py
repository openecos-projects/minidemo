#!/usr/bin/env python3
"""Pin-measured sustained 8N1 frames; frequency is distinct from baud divisor."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import tool

import hashlib,json,pathlib,re,subprocess
P=pathlib.Path(__file__).resolve().parents[1];O=P/'build/performance';O.mkdir(exist_ok=True)
source=(P/'sim/uart_tb.sv').read_text();start=source.index('    initial begin\n        reg[7:0] l,d,v,status;');end=source.index('    initial begin #100000000;',start)
main='''    realtime first=-1,last=-1;
    always @(last_start)if(last_start>0)begin
        if(first<0)first=last_start;
        last=last_start;
    end
    initial begin
        reset_uart();configure(3,1);
        for(int i=0;i<16;i++)begin expect_tx(8'(i*17),3,1);write_reg(0,8'(i*17));end
        wait_tx();
        $display("UART_PERF frames=%0d frame_pclk=%0.6f bytes_per_second=%0.6f",tx_frames,(last-first)/15/(2*half_ps/1000.0),15.0e9/(last-first));
        $finish;
    end
'''
tb=O/'performance_tb.sv';tb.write_text(source[:start]+main+source[end:]);files=[p for p in sorted((P/'rtl').glob('*')) if p.name not in ('uart_defines.v','uart_apb.v')]
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();snapshot={str(p):sha(p) for p in [*files,P/'sim/uart_tb.sv',tb,pathlib.Path(__file__)]}
iv=tool('iverilog', 'IVERILOG');r=subprocess.run([iv,'-g2012','-s','uart_tb','-I'+str(P/'rtl'),'-o',str(O/'perf.vvp'),str(tb),*map(str,files)],capture_output=True,text=True);assert not r.returncode,r.stderr
rows=[]
for half in (5000,2500,1667,1500):
 r=subprocess.run([iv.replace('iverilog','vvp'),str(O/'perf.vvp'),f'+half_ps={half}'],capture_output=True,text=True,timeout=60);log=r.stdout+r.stderr;(O/(str(half)+'.log')).write_text(log)
 assert not r.returncode and 'UART_PERF frames=16' in log,log
 frame,bps=map(float,re.search(r'frame_pclk=([\d.]+) bytes_per_second=([\d.]+)',log).groups())
 rows.append({'pclk_MHz':500000/half,'baud_Mbps':500000/half/16,'frame_pclk':frame,'bytes_per_second':bps});print('UART_PERFORMANCE_PASS',rows[-1],flush=True)
assert snapshot=={n:sha(pathlib.Path(n)) for n in snapshot}
(O/'results.json').write_text(json.dumps({'files':snapshot,'results':rows},indent=2)+'\n')
