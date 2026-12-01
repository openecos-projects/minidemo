module fetch_formal(input clk);
    (* anyseq *) reg reset, redirect, req_ready, rsp_valid, inst_ready;
    (* anyseq *) reg [31:0] redirect_pc;
    wire req_valid, rsp_ready, inst_valid, inst_error;
    wire [31:0] req_addr, inst_pc, inst_data;
    reg bus_active=0;
    reg [31:0] bus_addr;
    reg past_valid=0;
    reg [31:0] expected_pc;
    rv32_fetch dut (
        .clk(clk), .reset(reset), .redirect(redirect), .redirect_pc(redirect_pc),
        .req_valid(req_valid), .req_ready(req_ready), .req_addr(req_addr),
        .rsp_valid(rsp_valid), .rsp_ready(rsp_ready), .rsp_data(bus_addr ^ 32'h1234abcd),
        .rsp_error(bus_addr[4]), .inst_valid(inst_valid), .inst_ready(inst_ready),
        .inst_pc(inst_pc), .inst_data(inst_data), .inst_error(inst_error)
    );
    always @(posedge clk) begin
        past_valid<=1;
        if (!past_valid) assume(reset);
        assume(!rsp_valid || bus_active);
        if (reset) begin
            bus_active<=0;
            expected_pc<=32'h30000000;
        end else begin
            if (rsp_valid && rsp_ready) bus_active<=0;
            if (req_valid && req_ready) begin
                assert(!bus_active || (rsp_valid && rsp_ready));
                bus_active<=1;
                bus_addr<=req_addr;
            end
            if (past_valid && !$past(reset)) begin
                if ($past(req_valid && !req_ready)) begin
                    assert(req_valid);
                    assert(req_addr==$past(req_addr));
                end
                if ($past(inst_valid && !inst_ready && !redirect)) begin
                    assert(inst_valid);
                    assert(inst_pc==$past(inst_pc));
                    assert(inst_data==$past(inst_data));
                    assert(inst_error==$past(inst_error));
                end
            end
            if (redirect) expected_pc<=redirect_pc;
            else if (inst_valid && inst_ready) begin
`ifdef SEQUENCE_CHECK
                assert(inst_pc==expected_pc);
                assert(inst_data==(inst_pc ^ 32'h1234abcd));
                assert(inst_error==inst_pc[4]);
`endif
                expected_pc<=expected_pc+4;
            end
        end
    end
endmodule
