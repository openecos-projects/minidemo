// Tool diagnostic only. This is not a reduced replacement for a SoC branch.
module sram_clock_probe (
    input wire clk,
    input wire [8:0] address,
    input wire [31:0] write_data,
    input wire write_enable,
    output reg [31:0] read_data
);
    reg [8:0] address_q;
    reg [31:0] data_q;
    reg write_q;
    wire [31:0] memory_q;
    always @(posedge clk) begin
        address_q <= address;
        data_q <= write_data;
        write_q <= write_enable;
        read_data <= memory_q;
    end
    ics55_ecos_sram_512x32_m4_vt2_ports memory (
        .CLK(clk), .A(address_q), .D(data_q), .Q(memory_q),
        .CEB(1'b0), .GWEB(~write_q), .WEB(32'b0), .MARE(1'b0), .MAR(4'b1000)
    );
endmodule
