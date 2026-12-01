module srt_step_formal;
    (* anyconst *) reg [31:0] divisor;
    (* anyconst *) reg signed [35:0] partial;
    (* anyconst *) reg [1:0] next_bits;
    wire [35:0] d={4'b0,divisor};
    wire [35:0] half_threshold=(d+1)>>1;
    wire [35:0] three_half_threshold=d+half_threshold;
    wire [35:0] half_minus_one=(d-1)>>1;
    wire [35:0] three_half_minus_one=d+half_minus_one;
    wire signed [2:0] digit;
    wire signed [35:0] next_partial;
    rv32_srt_step dut (.partial(partial),.next_bits(next_bits),.divisor(divisor),
        .half_threshold(half_threshold),.three_half_threshold(three_half_threshold),
        .half_minus_one(half_minus_one),.three_half_minus_one(three_half_minus_one),
        .digit(digit),.next_partial(next_partial));
    wire signed [39:0] r={{4{partial[35]}},partial};
    wire signed [39:0] nr={{4{next_partial[35]}},next_partial};
    wire signed [39:0] d_wide={8'b0,divisor};
    wire signed [39:0] bits_wide={38'b0,next_bits};
    always @* begin
        assume(divisor[31]);
        assume(2*r>=-d_wide && 2*r<=d_wide);
        assert(digit>=-2 && digit<=2);
        case(digit)
            -2:assert(nr==4*r+bits_wide+2*d_wide);
            -1:assert(nr==4*r+bits_wide+d_wide);
            0:assert(nr==4*r+bits_wide);
            1:assert(nr==4*r+bits_wide-d_wide);
            2:assert(nr==4*r+bits_wide-2*d_wide);
            default:assert(0);
        endcase
        assert(2*nr>=-d_wide && 2*nr<=d_wide);
    end
endmodule
