// Two requesters to one ordered request/response target; round-robin arbitration.
module rv32_bus_arb (
    input wire clk, reset,
    input wire i_valid,
    output wire i_ready,
    input wire [31:0] i_addr,
    output wire i_rsp_valid,
    input wire i_rsp_ready,
    output wire [31:0] i_rdata,
    output wire i_error,
    input wire d_valid,
    output wire d_ready,
    input wire [31:0] d_addr,d_wdata,
    input wire d_write,
    input wire [3:0] d_wstrb,d_rmask,
    output wire d_rsp_valid,
    input wire d_rsp_ready,
    output wire [31:0] d_rdata,
    output wire d_error,
    output wire req_valid,
    input wire req_ready,
    output wire [31:0] req_addr,req_wdata,
    output wire req_write,
    output wire req_fetch,
    output wire [3:0] req_wstrb,req_rmask,
    input wire rsp_valid,
    output wire rsp_ready,
    input wire [31:0] rsp_rdata,
    input wire rsp_error
);
    reg last_d, owner_d;
    reg locked, locked_d;
    wire choose_d=locked ? locked_d : d_valid && (!i_valid || !last_d);
    assign req_valid=!reset && (choose_d ? d_valid : i_valid);
    assign req_addr=choose_d ? d_addr : i_addr;
    assign req_wdata=choose_d ? d_wdata : 32'b0;
    assign req_write=choose_d && d_write;
    assign req_fetch=!choose_d;
    assign req_wstrb=choose_d ? d_wstrb : 4'b0;
    assign req_rmask=choose_d ? d_rmask : 4'hf;
    assign i_ready=!reset && !choose_d && req_ready;
    assign d_ready=!reset && choose_d && req_ready;
    assign i_rsp_valid=rsp_valid && !owner_d;
    assign d_rsp_valid=rsp_valid && owner_d;
    assign rsp_ready=owner_d ? d_rsp_ready : i_rsp_ready;
    assign i_rdata=rsp_rdata;
    assign d_rdata=rsp_rdata;
    assign i_error=rsp_error;
    assign d_error=rsp_error;
    always @(posedge clk) begin
        if (reset) begin last_d<=0;owner_d<=0;locked<=0;locked_d<=0;end
        else if (req_valid) begin
            if (req_ready) begin owner_d<=choose_d;last_d<=choose_d;locked<=0;end
            else if (!locked) begin locked<=1;locked_d<=choose_d;end
        end
    end
endmodule
