// Additional integration wrapper; original compatible APB wrapper stays available.
module uart_opt_uart_apb_irq (
    input wire clk, resetn,
    input wire psel, penable, pwrite,
    input wire [31:0] paddr, pwdata,
    output wire pready,
    output wire [31:0] prdata,
    input wire uart_rx,
    output wire uart_tx, irq
);
    wire write_enable=resetn && psel && penable && pwrite;
    wire read_enable=resetn && psel && penable && !pwrite;
    wire [7:0] write_byte=8'(pwdata >> {paddr[1:0],3'b0});
    wire [7:0] read_byte;
    reg [7:0] delayed_write;
    always @(posedge clk) delayed_write<=write_byte;
    assign pready=psel && penable;
    assign prdata={4{read_byte}};
    wire unused_rts,unused_dtr;
    wire unused_address=&{1'b0,paddr[31:3]};
    uart_opt_uart_regs registers (
        .clk(clk), .wb_rst_i(!resetn), .wb_addr_i(paddr[2:0]),
        .wb_dat_i(pwrite ? write_byte : delayed_write), .wb_dat_o(read_byte),
        .wb_we_i(write_enable), .wb_re_i(read_enable), .modem_inputs(4'b1000),
        .stx_pad_o(uart_tx), .srx_pad_i(uart_rx), .rts_pad_o(unused_rts),
        .dtr_pad_o(unused_dtr), .int_o(irq)
    );
endmodule
