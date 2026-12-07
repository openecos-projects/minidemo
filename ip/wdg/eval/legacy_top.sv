module ecos_wdg(input clk,resetn,psel,penable,pwrite,input [31:0] paddr,pwdata,input [3:0] pstrb,input rtc_i,output [31:0] prdata,output pready,pslverr,reset_req);
apb4_wdg dut(.apb4_pclk(clk),.apb4_presetn(resetn),.apb4_psel(psel),.apb4_penable(penable),.apb4_pwrite(pwrite),.apb4_paddr(paddr),.apb4_pwdata(pwdata),.apb4_pstrb(pstrb),.apb4_pprot(3'b0),.apb4_pready(pready),.apb4_pslverr(pslverr),.apb4_prdata(prdata),.wdg_rtc_clk_i(rtc_i),.wdg_rst_o(reset_req));
endmodule
