#!/usr/bin/env python3
"""Reset during a real DIV=255 high pulse, at both RTL and CX55 gate level."""

# Resolve shared configuration relative to this checkout, not the working directory.
import sys as _project_sys
from pathlib import Path as _ProjectPath
_project_sys.path.insert(0, str(_ProjectPath(__file__).resolve().parents[3] / "tools"))
from project_env import tool

import hashlib,json,os,pathlib,re,shutil,subprocess
P=pathlib.Path(__file__).resolve().parents[1];OUT=P/'build';ROOT=P.parents[1]
source=(P/'sim/ip_tb.sv').read_text()
start=source.index('    initial begin\n        logic[127:0] rx;')
end=source.index('    initial begin #10000000000;',start)
main='''    initial begin
        realtime risen,fallen;
        integer offset;
        #2000;@(negedge clk);#0.002;resetn=1;monitor=1;wait_fast();
        for(int cmd=0;cmd<2;cmd++)for(int mode=0;mode<4;mode++)for(int point=0;point<5;point++)begin
            offset=point==0?0:point==1?1:point==2?127:point==3?254:255;
            configure(32'h80b05|(32'(mode)<<4),255,0);
            write_reg(12,32'h0008ffff);wait_fast();
            model_enabled=0;command_test=1'(cmd);
            expected_tx_negedge=~(mode[1]^mode[0]);expected_rx_negedge=mode[1]^mode[0];
            if(cmd)begin
                write_reg(20,32'h00020080|(32'(mode)<<8));write_reg(24,1);
            end else begin
                @(negedge clk);#0.002;addr=MAP_BASE+'h1234;sel=1;en=0;wr=0;
                @(negedge clk);#0.002;en=1;
            end
            wait(selected);
            // Ignore the initial CPOL level: exercise a real low->high pulse.
            @(negedge sck);@(posedge sck);risen=$realtime;
            fork
                begin @(negedge sck);fallen=$realtime;end
                begin
                    repeat(offset)@(posedge clk);
                    #0.123;resetn=0;sel=0;en=0;
                    #0.357;resetn=1;
                end
            join
            if(cmd && fallen-risen+0.001<256*2*half_ps/1000.0)
                $fatal(1,"RESET_TRUNCATED_COMMAND_HIGH mode=%0d offset=%0d width=%0.3f",mode,offset,fallen-risen);
            if(fallen-risen<4.0)$fatal(1,"RESET_RUNT_PULSE");
            wait_fast();
            if(selected || sck!==0 || irq!==0)$fatal(1,"RESET_RECOVERY");
            monitor_map_mode=0;monitor_map_div=0;monitor_cmd_div=1;command_test=0;model_enabled=1;
            expected_map_mask=NCS'(1);expected_opcode='h0b;header_bits=32;dummy_bits=8;
            mapped('h684);reset_tests++;
        end
        $display("RESET_BOUNDARY_PASS resets=%0d max_div=255 modes=4 high_offsets=0,1,127,254,255",reset_tests);
        $finish;
    end
'''
tb=OUT/'reset_boundaries_tb.sv';tb.write_text(source[:start]+main+source[end:])
iv=os.environ.get('IVERILOG',tool('iverilog', 'IVERILOG'))
vvp=os.environ.get('VVP',str(pathlib.Path(iv).with_name('vvp')))
rtl=sorted((P/'rtl').glob('*.sv'));netlist=OUT/'synth/mapped.v'
files=[*rtl,P/'sim/ip_tb.sv',pathlib.Path(__file__),tb,netlist]
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
snapshot={str(p.relative_to(P)):digest(p) for p in files};rows=[]
for gate in (False,True):
    name='reset_boundaries_gate' if gate else 'reset_boundaries_rtl'
    cmd=[iv,'-g2012','-s','ip_tb','-o',str(OUT/(name+'.vvp')),str(tb)]
    if gate:cmd+=['-DGATE_NETLIST',str(netlist),str(ROOT/'build/vendor_flash/cx55_functional.v')]
    else:cmd+=list(map(str,rtl))
    r=subprocess.run(cmd,capture_output=True,text=True);(OUT/(name+'-compile.log')).write_text(r.stdout+r.stderr)
    assert r.returncode==0,r.stderr
    r=subprocess.run([vvp,str(OUT/(name+'.vvp'))],cwd=OUT,capture_output=True,text=True,timeout=180)
    log=r.stdout+r.stderr;(OUT/(name+'.log')).write_text(log)
    assert r.returncode==0 and 'RESET_BOUNDARY_PASS resets=40' in log and not re.search(r'FATAL|WARNING|VIOLATION|ERROR|warning:|error:',log),log[-3000:]
    print(name,log.strip(),flush=True);rows.append({'name':name,'summary':log.strip()})
assert snapshot=={str(p.relative_to(P)):digest(p) for p in files},'Sources changed during regression'
(OUT/'reset_boundaries.json').write_text(json.dumps({'files':snapshot,'results':rows},indent=2)+'\n')
