#!/usr/bin/env python3
"""Measure service latency and legal back-to-back APB word throughput separately."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import tool

import hashlib,json,os,pathlib,re,shutil,subprocess
P=pathlib.Path(__file__).resolve().parents[1];OUT=P/'build/performance';OUT.mkdir(exist_ok=True)
iv=os.environ.get('IVERILOG',tool('iverilog', 'IVERILOG'))
vvp=os.environ.get('VVP',str(pathlib.Path(iv).with_name('vvp')))
src=(P/'sim/ip_tb.sv').read_text()
start=src.index('    initial begin\n        logic[127:0] rx;')
end=src.index('    initial begin #10000000000;',start)
body='''    initial begin
        logic[31:0] got,want;
        realtime first_ack,last_ack;
        integer timeout;
        #2050;@(negedge clk);#0.002;resetn=1;monitor=1;wait_fast();
        configure(32'h80b05,0,0);
        mapped('h600);$display("PERF initial_cycles=%0d",last_access_cycles);
        mapped('h604);$display("PERF sequential_cycles=%0d",last_access_cycles);
        mapped('h700);$display("PERF random_cycles=%0d",last_access_cycles);
        @(negedge clk);#0.002;
        for(int i=0;i<64;i++)begin
            addr=MAP_BASE+'h1000+32'(i*4);sel=1;en=0;wr=0;strb=0;
            @(negedge clk);#0.002;en=1;timeout=0;
            do begin @(posedge clk);if(++timeout>1000)$fatal(1,"PERF_TIMEOUT");end while(ready!==1);
            if(error!==0)$fatal(1,"PERF_APB_ERROR");
            got=rdata;for(int b=0;b<4;b++)want[b*8+:8]=byte_at('h1000+32'(i*4+b));
            if(got!==want)$fatal(1,"PERF_DATA");
            if(i==0)first_ack=$realtime;last_ack=$realtime;
            @(negedge clk);#0.002;en=0;
        end
        sel=0;
        $display("PERF_STREAM cycles_per_word=%0.6f MB_s=%0.6f",(last_ack-first_ack)/63/(2*half_ps/1000.0),4*63*1000/(last_ack-first_ack));
        $finish;
    end
'''
tb=OUT/'performance_tb.sv';tb.write_text(src[:start]+body+src[end:])
rtl=sorted((P/'rtl').glob('*.sv'));sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
sources=[*rtl,P/'sim/ip_tb.sv',pathlib.Path(__file__),tb];snapshot={str(p.relative_to(P)):sha(p) for p in sources}
r=subprocess.run([iv,'-g2012','-s','ip_tb','-o',str(OUT/'performance.vvp'),str(tb),*map(str,rtl)],capture_output=True,text=True)
(OUT/'compile.log').write_text(r.stdout+r.stderr);assert r.returncode==0,r.stderr[-3000:]
rows=[]
for label,half in [('pclk100',5000),('pclk125',4000),('pclk200',2500),('pclk216',2315)]:
    r=subprocess.run([vvp,str(OUT/'performance.vvp'),f'+half_ps={half}'],capture_output=True,text=True,timeout=60)
    log=r.stdout+r.stderr;(OUT/(label+'.log')).write_text(log)
    assert r.returncode==0 and 'PERF_STREAM' in log,log
    values={k:float(v) for k,v in re.findall(r'(\w+)=([0-9.]+)',log)}
    rows.append({'name':label,'pclk_MHz':500000/half,'sck_MHz':250000/half,**values})
assert snapshot=={str(p.relative_to(P)):sha(p) for p in sources}
(OUT/'results.json').write_text(json.dumps({'files':snapshot,'results':rows},indent=2)+'\n')
for row in rows:print('PERFORMANCE_PASS',row)
