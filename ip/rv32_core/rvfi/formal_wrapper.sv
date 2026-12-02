// Unconstrained one-outstanding native buses. Data/error are chosen when a
// request is accepted and retained until its response completes. No ISA,
// register, address or operand restrictions are imposed here.
module rvfi_wrapper(input clock,reset,`RVFI_OUTPUTS `RVFI_BUS_OUTPUTS);
    wire clk=clock;
    (* anyseq *) reg allow_i,allow_d,return_i,return_d;
    (* anyseq *) reg [31:0] arbitrary_i_data,arbitrary_d_data;
    (* anyseq *) reg arbitrary_i_error,arbitrary_d_error;
    (* anyseq *) reg irq_external,irq_timer,irq_software;
    wire i_req_valid,i_req_ready,i_rsp_valid,i_rsp_ready,i_rsp_error;
    wire [31:0] i_req_addr,i_rsp_data;
    wire d_req_valid,d_req_ready,d_req_write,d_rsp_valid,d_rsp_ready,d_rsp_error;
    wire [31:0] d_req_addr,d_req_wdata,d_rsp_data;
    wire [3:0] d_req_rmask,d_req_wstrb;
    reg i_pending,d_pending;
    reg [31:0] i_data,d_data;
    reg i_error,d_error;
    wire i_accept=i_req_valid && i_req_ready;
    wire d_accept=d_req_valid && d_req_ready;
    assign i_req_ready=!reset && allow_i && (!i_pending || (i_rsp_valid && i_rsp_ready));
    assign d_req_ready=!reset && allow_d && (!d_pending || (d_rsp_valid && d_rsp_ready));
    assign i_rsp_valid=!reset && i_pending && return_i;
    assign d_rsp_valid=!reset && d_pending && return_d;
    assign i_rsp_data=i_data;
    assign d_rsp_data=d_data;
    assign i_rsp_error=i_error;
    assign d_rsp_error=d_error;
    always @(posedge clock)begin
        if(reset)begin i_pending<=0;d_pending<=0;end
        else begin
            if(i_rsp_valid && i_rsp_ready)i_pending<=0;
            if(d_rsp_valid && d_rsp_ready)d_pending<=0;
            if(i_accept)begin i_pending<=1;i_data<=arbitrary_i_data;i_error<=arbitrary_i_error;end
            if(d_accept)begin d_pending<=1;d_data<=arbitrary_d_data;d_error<=arbitrary_d_error;end
            // The core must keep response-ready asserted for each accepted
            // transaction; therefore the response sources never revoke valid.
            if(i_pending)assert(i_rsp_ready);
            if(d_pending)assert(d_rsp_ready);
        end
    end
    rv32_checked #(.RESET_PC(32'h80000000)) u_core(
        .clk(clk),.reset(reset),.irq_external(irq_external),.irq_timer(irq_timer),.irq_software(irq_software),
        .i_req_valid(i_req_valid),.i_req_ready(i_req_ready),.i_req_addr(i_req_addr),
        .i_rsp_valid(i_rsp_valid),.i_rsp_ready(i_rsp_ready),.i_rsp_data(i_rsp_data),.i_rsp_error(i_rsp_error),
        .d_req_valid(d_req_valid),.d_req_ready(d_req_ready),.d_req_addr(d_req_addr),
        .d_req_write(d_req_write),.d_req_wdata(d_req_wdata),.d_req_wstrb(d_req_wstrb),.d_req_rmask(d_req_rmask),
        .d_rsp_valid(d_rsp_valid),.d_rsp_ready(d_rsp_ready),.d_rsp_data(d_rsp_data),.d_rsp_error(d_rsp_error),
        `RVFI_CONN
    );
`ifdef RISCV_FORMAL_BUS
    assign rvfi_bus_valid={d_accept,i_accept};
    assign rvfi_bus_insn=2'b01;
    assign rvfi_bus_data=2'b10;
    assign rvfi_bus_fault={arbitrary_d_error,arbitrary_i_error};
    assign rvfi_bus_addr={d_req_addr,i_req_addr};
    assign rvfi_bus_rmask={d_req_rmask,4'b1111};
    assign rvfi_bus_wmask={d_req_wstrb,4'b0000};
    assign rvfi_bus_rdata={arbitrary_d_data,arbitrary_i_data};
    assign rvfi_bus_wdata={d_req_wdata,32'b0};
`endif
endmodule
