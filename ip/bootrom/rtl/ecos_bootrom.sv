// Read-only initialized ROM. One outstanding response; one/two-cycle read.
module ecos_bootrom #(
    parameter logic [31:0] BASE_ADDR=32'h00010000,
    parameter integer WORDS=1024,
    parameter integer READ_LATENCY=1
)(
    input wire clk,reset,
    input wire req_valid,output wire req_ready,
    input wire [31:0] req_addr,input wire req_write,
    output reg rsp_valid,input wire rsp_ready,
    output wire [31:0] rsp_rdata,output reg rsp_error
);
    localparam integer AW=$clog2(WORDS);
    wire [31:0] offset=req_addr-BASE_ADDR;
    wire bad_request=req_write || req_addr<BASE_ADDR || offset>=WORDS*4 || |req_addr[1:0];
`ifdef ECOS_BOOTROM_MACRO
    wire macro_read;
    wire [31:0] macro_data;
    ics55_ecos_rom_1024x32_m8_b1_vt1_ports boot_image (
        .A(offset[11:2]),.CEB(!macro_read),.CLK(clk),.MARE(1'b0),.MAR(4'b1000),.Q(macro_data)
    );
    if(READ_LATENCY==1)begin: single_cycle
        assign req_ready=!reset && (!rsp_valid || rsp_ready);
        assign macro_read=req_valid && req_ready && !bad_request;
        assign rsp_rdata=rsp_error ? 32'b0 : macro_data;
        always @(posedge clk)begin
            if(reset)begin rsp_valid<=0;rsp_error<=0;end
            else if(req_ready)begin
                rsp_valid<=req_valid;
                if(req_valid)rsp_error<=bad_request;
            end
        end
    end else begin: two_cycle
        reg pending,pending_bad;
        reg [31:0] data_reg;
        assign req_ready=!reset && !pending && !rsp_valid;
        assign macro_read=req_valid && req_ready && !bad_request;
        assign rsp_rdata=data_reg;
        always @(posedge clk) begin
            if(reset)begin pending<=0;pending_bad<=0;rsp_valid<=0;data_reg<=0;rsp_error<=0;end
            else begin
                if(rsp_valid && rsp_ready)rsp_valid<=0;
                if(pending)begin pending<=0;rsp_valid<=1;rsp_error<=pending_bad;data_reg<=pending_bad ? 32'b0 : macro_data;end
                if(req_valid && req_ready)begin pending<=1;pending_bad<=bad_request;end
            end
        end
    end
`else
    if(READ_LATENCY==1)begin: single_cycle
        wire [31:0] data;
        reg [31:0] data_reg;
        ecos_bootrom_image image(.address(32'(AW'(offset>>2))),.data(data));
        assign req_ready=!reset && (!rsp_valid || rsp_ready);
        assign rsp_rdata=data_reg;
        always @(posedge clk)begin
            if(reset)begin rsp_valid<=0;rsp_error<=0;data_reg<=0;end
            else if(req_ready)begin
                rsp_valid<=req_valid;
                if(req_valid)begin rsp_error<=bad_request;data_reg<=bad_request ? 32'b0 : data;end
            end
        end
    end else begin: two_cycle
        reg pending,bad;
        reg [AW-1:0] index;
        reg [31:0] data_reg;
        wire [31:0] data;
        ecos_bootrom_image image(.address(32'(index)),.data(data));
        assign req_ready=!reset && !pending && !rsp_valid;
        assign rsp_rdata=data_reg;
        always @(posedge clk) begin
            if(reset)begin pending<=0;bad<=0;index<=0;rsp_valid<=0;data_reg<=0;rsp_error<=0;end
            else begin
                if(rsp_valid && rsp_ready)rsp_valid<=0;
                if(pending)begin pending<=0;rsp_valid<=1;rsp_error<=bad;data_reg<=bad ? 32'b0 : data;end
                if(req_valid && req_ready)begin pending<=1;index<=AW'(offset>>2);bad<=bad_request;end
            end
        end
    end
`endif
`ifndef SYNTHESIS
    initial begin assert(READ_LATENCY==1 || READ_LATENCY==2);assert(WORDS>=2 && (WORDS&(WORDS-1))==0);assert(BASE_ADDR[1:0]==0);end
`ifdef ECOS_BOOTROM_MACRO
    initial assert(WORDS==1024) else $fatal(1,"Generated ROM macro requires WORDS=1024");
`endif
`endif
endmodule
