module rv32_alu (
    input logic [31:0] a, b,
    input logic [3:0] op,
    output logic [31:0] result
);
    wire [31:0] arithmetic;
    wire subtract=op==1;
    rv32_add32 adder (.a(a), .b(b^{32{subtract}}), .cin(subtract), .sum(arithmetic));
    // ADD SUB SLL SLT SLTU XOR SRL SRA OR AND.
    always_comb begin
        case (op)
            4'd0,4'd1: result = arithmetic;
            4'd2: result = a << b[4:0];
            4'd3: result = {31'b0, $signed(a) < $signed(b)};
            4'd4: result = {31'b0, a < b};
            4'd5: result = a ^ b;
            4'd6: result = a >> b[4:0];
            4'd7: result = $signed(a) >>> b[4:0];
            4'd8: result = a | b;
            4'd9: result = a & b;
            default: result = 0;
        endcase
    end
endmodule
