// Functional CPU boundary. Unconnected verification ports are optimized away.
module core_synth (
    input wire clk, reset,
    input wire irq_external, irq_timer, irq_software,
    output wire i_req_valid,
    input wire i_req_ready,
    output wire [31:0] i_req_addr,
    input wire i_rsp_valid,
    output wire i_rsp_ready,
    input wire [31:0] i_rsp_data,
    input wire i_rsp_error,
    output wire d_req_valid,
    input wire d_req_ready,
    output wire [31:0] d_req_addr, d_req_wdata,
    output wire d_req_write,
    output wire [3:0] d_req_wstrb, d_req_rmask,
    input wire d_rsp_valid,
    output wire d_rsp_ready,
    input wire [31:0] d_rsp_data,
    input wire d_rsp_error
);
    rv32_core core (
        .clk(clk), .reset(reset), .i_req_valid(i_req_valid), .i_req_ready(i_req_ready),
        .irq_external(irq_external), .irq_timer(irq_timer), .irq_software(irq_software),
        .i_req_addr(i_req_addr), .i_rsp_valid(i_rsp_valid), .i_rsp_ready(i_rsp_ready),
        .i_rsp_data(i_rsp_data), .i_rsp_error(i_rsp_error),
        .d_req_valid(d_req_valid), .d_req_ready(d_req_ready), .d_req_addr(d_req_addr),
        .d_req_wdata(d_req_wdata), .d_req_write(d_req_write), .d_req_wstrb(d_req_wstrb),
        .d_req_rmask(d_req_rmask),
        .d_rsp_valid(d_rsp_valid), .d_rsp_ready(d_rsp_ready), .d_rsp_data(d_rsp_data), .d_rsp_error(d_rsp_error)
    );
endmodule
