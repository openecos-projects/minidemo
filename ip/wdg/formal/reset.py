#!/usr/bin/env python3
"""Inductive reset pulse/cause proof on the real reset controller."""
import json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,run,sha,tool
out=ROOT/'build/wdg/reset_proof';out.mkdir(parents=True,exist_ok=True)
rtl=IP/'rtl/ecos_reset_ctrl.sv';inputs=[rtl,Path(__file__).resolve(),IP/'eval/common.py']
# Independent reference uses elapsed time since most recent reset request.
harness='''module reset_proof(input clk,cold_reset,wdg_req,sw_req,input [2:0] clear_cause,output ok);
wire sys_reset;wire [2:0] cause;
ecos_reset_ctrl dut(.*);
reg [4:0] age;reg [2:0] expected;
always @(posedge clk or posedge cold_reset)begin
 if(cold_reset)begin age<=0;expected<=1;end
 else begin
  if(wdg_req||sw_req)age<=0;else if(age<16)age<=age+1'b1;
  expected<=(expected&~clear_cause)|{sw_req,wdg_req,1'b0};
 end
end
assign ok=(sys_reset==(cold_reset||age<16))&&(cause==expected);
endmodule
'''
(out/'harness.sv').write_text(harness)
script=out/'prove.ys';script.write_text(f'read_verilog -sv {rtl} {out}/harness.sv\nprep -top reset_proof -flatten\nasync2sync\nopt_clean\nsat -seq 20 -tempinduct -set-at 1 cold_reset 1 -prove ok 1 -verify\n')
hashes={str(p):sha(p) for p in inputs};log=run([tool('yosys'),'-Q','-T','-s',script],out/'prove.log',timeout=120)
assert 'Induction step proven: SUCCESS!' in log
assert hashes=={str(p):sha(p) for p in inputs}
(out/'results.json').write_text(json.dumps(dict(status='PASS',inputs=hashes,harness_sha256=sha(out/'harness.sv'),config_sha256=sha(script),log_sha256=sha(out/'prove.log')),indent=2)+'\n');print('RESET_INDUCTION_PASS')
