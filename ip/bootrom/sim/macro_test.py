#!/usr/bin/env python3
"""Exercise the generated Boot ROM macro through its native bus wrapper."""
import argparse,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
ROM_NAME='ics55_ecos_rom_1024x32_m8_b1_vt1_ports'
ROM=ROOT/'lib/rom'/ROM_NAME
IP=ROOT/'ip/bootrom'
import sys
sys.path.insert(0,str(ROOT/'tools'))
from project_env import tool
sys.path.insert(0,str(ROOT/'sim/rv32'))
from build import build,sha
from verilator_model import generate

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,default=ROOT/'build/bootrom/macro');args=parser.parse_args()
    out=args.out.resolve();out.mkdir(parents=True,exist_ok=True);rows=[]
    model=ROM/(ROM_NAME+'.v');code=ROM/(ROM_NAME+'.romcode');wrapper=IP/'rtl/ecos_bootrom.sv';tb=IP/'sim/macro_tb.sv'
    adapter=generate(out/'rom_model_verilator.v')
    inputs=[model,code,wrapper,tb,Path(__file__),IP/'sim/verilator_model.py',IP/'sim/macro_main.cpp',ROOT/'sim/rv32/sram_vendor.vlt',Path(tool('iverilog')),Path(tool('vvp'))]
    hashes={str(p):sha(p) for p in inputs}
    for profile,selected in [('original',model),('adapter_iverilog',adapter),('adapter_verilator',adapter)]:
      for latency in [1,2]:
        case=out/f'{profile}_latency_{latency}';case.mkdir(exist_ok=True)
        binary=case/'macro.vvp'
        command=[tool('iverilog'),'-g2012','-DTX_TIMING_UNIT','-DECOS_BOOTROM_MACRO',f'-Ptb.LATENCY={latency}',
                 '-s','tb','-o',binary,wrapper,selected,tb]
        if profile=='adapter_verilator':
            binary=case/'obj/Vtb'
            command=[tool('verilator'),'--cc','--exe','--build','-j','2','--timing','--assert','--top-module','tb',f'-GLATENCY={latency}',
                     '--timescale','1ns/1ps','-DTX_TIMING_UNIT','-DECOS_BOOTROM_MACRO','-Wno-fatal',
                     '--Mdir',str(binary.parent),str(ROOT/'sim/rv32/sram_vendor.vlt'),str(wrapper),str(selected),str(tb),str(IP/'sim/macro_main.cpp')]
            build(binary,command,'vendor',[model,code,IP/'sim/verilator_model.py'])
            (case/'compile.log').write_text(binary.with_name(binary.name+'.build.log').read_text())
            runner=[str(binary)]
        else:
            compiled=subprocess.run(list(map(str,command)),cwd=ROOT,text=True,capture_output=True,timeout=300)
            (case/'compile.log').write_text(compiled.stdout+compiled.stderr)
            if compiled.returncode:raise RuntimeError((case/'compile.log').read_text())
            runner=[tool('vvp'),str(binary)]
        run=subprocess.run([*runner,f'+ROMCODE={code}'],cwd=ROM,text=True,capture_output=True,timeout=600)
        log=case/'run.log';log.write_text(run.stdout+run.stderr)
        expected=f'ROM_MACRO_BUS_PASS latency={latency} words=1024 errors=3 held_cycles=84 streamed={64 if latency==1 else 0}'
        assert run.returncode==0 and expected in run.stdout and 'Error_Message' not in run.stdout and 'Warning_Message' not in run.stdout,log.read_text()
        rows.append({'profile':profile,'latency':latency,'result':expected,'compile_log_sha256':sha(case/'compile.log'),'run_log_sha256':sha(log),'binary_sha256':sha(binary)})
        print(profile,expected,flush=True)
    invalid=out/'invalid_address.sv'
    invalid.write_text('''`timescale 1ns/1ps
module tb;
reg [9:0] address=0;reg clk=0,ceb=1;wire [31:0] q;
reg [31:0] image[0:1023];
ics55_ecos_rom_1024x32_m8_b1_vt1_ports dut(.A(address),.CLK(clk),.CEB(ceb),.MARE(1'b0),.MAR(4'b1000),.Q(q));
initial begin
$readmemb("ics55_ecos_rom_1024x32_m8_b1_vt1_ports.romcode",image);
#5;ceb=0;#5;clk=1;#2;if(q!==image[0])$fatal(1,"Initial valid read failed");
#3;clk=0;#5;address=10'bx;#5;clk=1;#2;
if(q!==32'bx)$fatal(1,"Original model did not invalidate X address");
$display("ORIGINAL_X_ADDRESS_REJECTED");$finish;
end
endmodule
''')
    for profile,selected in [('original',model),('adapter',adapter)]:
        binary=out/(profile+'_invalid.vvp')
        compiled=subprocess.run([tool('iverilog'),'-g2012','-DTX_TIMING_UNIT','-s','tb','-o',str(binary),str(selected),str(invalid)],text=True,capture_output=True)
        (out/(profile+'_invalid_compile.log')).write_text(compiled.stdout+compiled.stderr);assert compiled.returncode==0
        run=subprocess.run([tool('vvp'),str(binary)],cwd=ROM,text=True,capture_output=True)
        (out/(profile+'_invalid.log')).write_text(run.stdout+run.stderr)
        if profile=='original':assert run.returncode==0 and 'ORIGINAL_X_ADDRESS_REJECTED' in run.stdout
        else:assert run.returncode!=0 and 'ROM_INVALID_ADDRESS_REQUIRES_FOUR_STATE_MODEL' in run.stdout
    print('ROM_ADAPTER_INVALID_ADDRESS_FAIL_CLOSED_PASS',flush=True)
    assert hashes=={str(p):sha(p) for p in inputs},'Macro test inputs changed during verification'
    report={'status':'PASS_GENERATED_MACRO_BUS','configuration':'1024x32 HVT, 8:1 mux, single bank','tests':rows,'adapter_invalid_address_rejected':True,'input_sha256':hashes,'scope':'Original compiler model in Icarus, adapter in Icarus and Verilator, both latencies and all 1024 words, continuous requests, invalid requests, reset and backpressure. Adapter rejects unsupported invalid/X cancellation. No SDF or silicon measurement.'}
    (out/'results.json').write_text(json.dumps(report,indent=2)+'\n')
if __name__=='__main__':main()
