#!/usr/bin/env python3
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'eval'))
from common import ROOT,IP,sha,run,tool
out=ROOT/'build/plic/legacy';out.mkdir(parents=True,exist_ok=True)
ports='''module ecos_plic(input clk,resetn,psel,penable,pwrite,input [31:0] paddr,pwdata,irq_i,input [3:0] pstrb,output [31:0] prdata,output pready,pslverr,irq_o);
apb4_plic dut(.apb4_pclk(clk),.apb4_presetn(resetn),.apb4_psel(psel),.apb4_penable(penable),.apb4_pwrite(pwrite),.apb4_paddr(paddr),.apb4_pwdata(pwdata),.apb4_pstrb(pstrb),.apb4_pprot(3'b0),.apb4_pready(pready),.apb4_pslverr(pslverr),.apb4_prdata(prdata),.plic_irq_i(irq_i),.plic_irq_o(irq_o));endmodule'''
(out/'top.sv').write_text(ports)
files=[IP/'vendor/rtl'/s for s in ['apb4_plic.sv','plic_core.sv','plic_gateway.sv','prio_tree.sv']]+[IP/'vendor/common/register.sv',IP/'vendor/common/edge_det.sv',out/'top.sv',IP/'sim/legacy.cpp']
run([tool('verilator'),'--cc','--exe','--build','-j','4','--top-module','ecos_plic','--no-timing','-Wno-fatal','-D__VERILOG__','-DSV_ASSRT_DISABLE','-I'+str(IP/'vendor/rtl'),'-I'+str(IP/'vendor/common'),'--Mdir',out/'obj',*files],out/'build.log')
log=run([out/'obj/Vecos_plic'],out/'test.log');assert 'PLIC_LEGACY_REPRODUCED' in log
(out/'results.json').write_text(json.dumps(dict(status='EXPECTED_LIMITATION_REPRODUCED',inputs={str(p):sha(p) for p in files+[Path(__file__).resolve()]},result=log),indent=2)+'\n');print(log)
