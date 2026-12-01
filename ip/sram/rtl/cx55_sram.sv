// One registered response, one request per cycle when the response is consumed.
// The macro supplies synchronous Q; no reset or inferred flop array is synthesized.
module cx55_sram #(
    parameter integer WORDS = 8192,
    parameter integer BANK_WORDS = 512,
    parameter logic [31:0] BASE_ADDR = 32'h8000_0000,
    parameter bit SIM_MODEL = 0
) (
    input  logic clk,
    input  logic reset,
    input  logic req_valid,
    output logic req_ready,
    input  logic [31:0] req_addr,
    input  logic req_write,
    input  logic [31:0] req_wdata,
    input  logic [3:0] req_wstrb,
    output logic rsp_valid,
    input  logic rsp_ready,
    output logic [31:0] rsp_rdata,
    output logic rsp_error
);
    localparam integer BANKS = WORDS / BANK_WORDS;
    localparam integer AW = $clog2(BANK_WORDS);
    localparam integer BW = BANKS > 1 ? $clog2(BANKS) : 1;
    wire [31:0] offset = req_addr - BASE_ADDR;
    wire bad_addr = req_addr < BASE_ADDR || offset >= WORDS*4 || req_addr[1:0] != 0;
    wire [BW-1:0] bank_addr = BW'(offset >> (AW+2));
    wire [AW-1:0] row_addr = offset[AW+1:2];
    wire [31:0] web = ~{{8{req_wstrb[3]}}, {8{req_wstrb[2]}},
                        {8{req_wstrb[1]}}, {8{req_wstrb[0]}}};
    wire fire = req_valid && req_ready;
    wire [31:0] bank_q [BANKS];
    logic [BW-1:0] response_bank;
    logic response_write;

    assign req_ready = !reset && (!rsp_valid || rsp_ready);
    assign rsp_rdata = rsp_error || response_write ? 32'b0 : bank_q[response_bank];

    always_ff @(posedge clk) begin
        if (reset) begin
            rsp_valid <= 0;
            rsp_error <= 0;
            response_bank <= 0;
            response_write <= 0;
        end else if (req_ready) begin
            rsp_valid <= req_valid;
            if (req_valid) begin
                rsp_error <= bad_addr;
                response_bank <= bank_addr;
                response_write <= req_write;
            end
        end
    end

    for (genvar b=0; b<BANKS; b=b+1) begin: banks
        wire ceb = !(fire && !bad_addr && bank_addr == BW'(b));
        if (SIM_MODEL) begin: model
            cx55_sram_model #(.WORDS(BANK_WORDS)) memory (
                .CLK(clk), .A(row_addr), .D(req_wdata), .CEB(ceb),
                .GWEB(!req_write), .WEB(web), .Q(bank_q[b])
            );
        end else if (BANK_WORDS == 512) begin: macro512
            ics55_ecos_sram_512x32_m4_vt2_ports memory (
                .CLK(clk), .A(row_addr), .D(req_wdata), .CEB(ceb),
                .GWEB(!req_write), .WEB(web), .MARE(1'b0), .MAR(4'b1000), .Q(bank_q[b])
            );
        end else if (BANK_WORDS == 1024) begin: macro1024
            ics55_ecos_sram_1024x32_m4_vt2_ports memory (
                .CLK(clk), .A(row_addr), .D(req_wdata), .CEB(ceb),
                .GWEB(!req_write), .WEB(web), .MARE(1'b0), .MAR(4'b1000), .Q(bank_q[b])
            );
        end else if (BANK_WORDS == 2048) begin: macro2048
            ics55_ecos_sram_2048x32_m8_vt2_ports memory (
                .CLK(clk), .A(row_addr), .D(req_wdata), .CEB(ceb),
                .GWEB(!req_write), .WEB(web), .MARE(1'b0), .MAR(4'b1000), .Q(bank_q[b])
            );
        end
    end

`ifndef SYNTHESIS
    initial begin
        assert(WORDS >= BANK_WORDS && WORDS % BANK_WORDS == 0);
        assert(BANK_WORDS == 512 || BANK_WORDS == 1024 || BANK_WORDS == 2048);
        assert((BANKS & (BANKS-1)) == 0);
        assert(BASE_ADDR[1:0] == 0);
    end
`endif
endmodule
