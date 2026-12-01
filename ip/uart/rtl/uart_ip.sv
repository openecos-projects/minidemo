// APB byte-addressed 16550 wrapper. Preserve original register addressing.
module uart_ip #(
    parameter EXTERNAL_MODEM = 0
)(
    input wire resetn, clk,
    input wire in_psel, in_penable,
    input wire [2:0] in_pprot,
    output wire in_pready, in_pslverr,
    input wire [31:0] in_paddr,
    input wire in_pwrite,
    output wire [31:0] in_prdata,
    input wire [31:0] in_pwdata,
    input wire [3:0] in_pstrb,
    input wire uart_rx,
    output wire uart_tx,
    input wire [3:0] modem_inputs,
    output wire irq, rts, dtr
);
    wire [7:0] rdata;
    wire [7:0] wdata;
`ifdef ENDIAN_BIG
    assign wdata=in_pwdata[(3-in_paddr[1:0])*8+:8];
`else
    assign wdata=in_pwdata[in_paddr[1:0]*8+:8];
`endif
    reg [7:0] delayed_wdata;
    always @(posedge clk) delayed_wdata<=wdata;
    assign in_pready=in_psel && in_penable;
    assign in_pslverr=1'b0;
    assign in_prdata=in_psel ? {4{rdata}} : 32'b0;
    uart_opt_uart_regs Uregs(.clk(clk),.wb_rst_i(~resetn),.wb_addr_i(in_paddr[2:0]),
        .wb_dat_i(in_pwrite ? wdata : delayed_wdata),.wb_dat_o(rdata),
        .wb_we_i(resetn && in_psel && in_penable && in_pwrite),
        .wb_re_i(resetn && in_psel && in_penable && !in_pwrite),
        .modem_inputs(EXTERNAL_MODEM ? modem_inputs : 4'b1000),
        .srx_pad_i(uart_rx),.stx_pad_o(uart_tx),.int_o(irq),.rts_pad_o(rts),.dtr_pad_o(dtr));
endmodule
