#!/usr/bin/env python3
"""Sequential equivalence with an explicit period-encoding invariant."""
import argparse,json,os,subprocess,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,sha,formal_bin
p=argparse.ArgumentParser();p.add_argument('--opt',type=int,default=9);a=p.parse_args()
out=ROOT/'build/pwm/equivalence';out.mkdir(parents=True,exist_ok=True)
inputs=[IP/'rtl/ecos_pwm.sv',Path(__file__).resolve(),IP/'eval/common.py'];hashes={str(p):sha(p) for p in inputs}
s=(IP/'rtl/ecos_pwm.sv').read_text().replace(' input wire clk,resetn,psel,penable,pwrite,',' output wire [136:0] state_probe,output wire [15:0] limit_probe,\n input wire clk,resetn,psel,penable,pwrite,')
s=s.replace('endmodule',"assign state_probe={ctrl,prescale,phase,period,count,cr0,cr1,cr2,cr3,pending,pwm_o,1'b0};\nassign limit_probe=period_limit;\nendmodule")
(out/'instrumented.sv').write_text(s)
h='''module pwm_equivalence(input clk);
(* anyseq *) reg resetn,psel,penable,pwrite;
(* anyseq *) reg [31:0] paddr,pwdata;
(* anyseq *) reg [3:0] pstrb;
wire [31:0] data[2];wire [3:0] pwm[2];wire [1:0] ready,error,irq;
wire [136:0] state_probe[2];wire [15:0] limit_probe[2];
reg initialized=0;
always @(posedge clk)begin
 initialized<=1;if(!initialized)assume(!resetn);
 if(initialized)begin
  assert(state_probe[0]==state_probe[1]);
  assert(limit_probe[0]==limit_probe[1]);
  assert(data[0]==data[1]);assert(pwm[0]==pwm[1]);
  assert(ready[0]==ready[1]);assert(error[0]==error[1]);assert(irq[0]==irq[1]);
 end
end
'''
for i,opt in enumerate([0,a.opt]):
 h+=f'ecos_pwm #(.OPT({opt})) u{i}(.clk(clk),.resetn(resetn),.psel(psel),.penable(penable),.pwrite(pwrite),.paddr(paddr),.pwdata(pwdata),.pstrb(pstrb),.prdata(data[{i}]),.pwm_o(pwm[{i}]),.pready(ready[{i}]),.pslverr(error[{i}]),.irq_o(irq[{i}]),.state_probe(state_probe[{i}]),.limit_probe(limit_probe[{i}]));\n'
(out/'harness.sv').write_text(h+'endmodule\n')
files=[out/'instrumented.sv',out/'harness.sv'];job=out/'prove.sby'
job.write_text('[options]\nmode prove\ndepth 4\ntimeout 300\n\n[engines]\nsmtbmc bitwuzla\n\n[script]\nread -formal '+' '.join(map(str,files))+'\nprep -top pwm_equivalence\n\n[files]\n'+'\n'.join(map(str,files))+'\n')
env=dict(os.environ);env['PATH']=str(formal_bin())+':'+env['PATH']
with (out/'prove.log').open('w') as log:proc=subprocess.run(['sby','-f',job],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
directory=out/'prove';log=(directory/'logfile.txt').read_text()
assert proc.returncode==0 and (directory/'status').read_text().split()[0]=='PASS',log[-3000:]
assert 'returned pass for basecase' in log and 'returned pass for induction' in log
model=directory/'model/design_smt2.smt2';assert model.read_text().count('; yosys-smt2-assert ')==7
assert hashes=={str(p):sha(p) for p in inputs}
for p in files:assert sha(directory/'src'/p.name)==sha(p)
(out/'results.json').write_text(json.dumps(dict(status='PASS',opt=a.opt,inputs=hashes,generated={str(p):sha(p) for p in files},config_sha256=sha(job),log_sha256=sha(out/'prove.log'),model_sha256=sha(model)),indent=2)+'\n')
print('PWM_RTL_EQUIVALENCE_PASS',a.opt)
