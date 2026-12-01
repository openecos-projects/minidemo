module rv32_regfile (
    input logic clk,
    input logic write_enable,
    input logic [4:0] write_addr,
    input logic [31:0] write_data,
    input logic [4:0] read_addr1, read_addr2,
    output logic [31:0] read_data1, read_data2
);
    logic [31:0] regs [1:31];
    always_ff @(posedge clk)
        if (write_enable && write_addr != 0) regs[write_addr] <= write_data;
    assign read_data1 = read_addr1 == 0 ? 32'b0 : regs[read_addr1];
    assign read_data2 = read_addr2 == 0 ? 32'b0 : regs[read_addr2];
endmodule
