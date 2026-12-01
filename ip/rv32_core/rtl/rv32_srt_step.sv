// Exact quotient-digit selection and parallel SRT remainder candidates.
module rv32_srt_step (
    input logic signed [35:0] partial,
    input logic [1:0] next_bits,
    input logic [31:0] divisor,
    input logic [35:0] half_threshold,three_half_threshold,half_minus_one,three_half_minus_one,
    output logic signed [2:0] digit,
    output logic [35:0] next_partial
);
    wire [35:0] divisor_ext={4'b0,divisor};
    wire signed [35:0] trial={partial[33:0],next_bits};

    always_comb begin
        if(trial>=$signed(three_half_threshold))digit=2;
        else if(trial>=$signed(half_threshold))digit=1;
        else if(~trial>=$signed(three_half_minus_one))digit=-2;
        else if(~trial>=$signed(half_minus_one))digit=-1;
        else digit=0;
    end
    wire [35:0] minus_one,minus_two,plus_one,plus_two;
    rv32_add36 subtract_one(.a(trial),.b(~divisor_ext),.cin(1'b1),.sum(minus_one));
    rv32_add36 subtract_two(.a(trial),.b(~(divisor_ext<<1)),.cin(1'b1),.sum(minus_two));
    rv32_add36 add_one(.a(trial),.b(divisor_ext),.cin(1'b0),.sum(plus_one));
    rv32_add36 add_two(.a(trial),.b(divisor_ext<<1),.cin(1'b0),.sum(plus_two));

    always_comb case(digit)
        2:next_partial=minus_two;
        1:next_partial=minus_one;
        -1:next_partial=plus_one;
        -2:next_partial=plus_two;
        default:next_partial=trial;
    endcase
    wire unused_partial=&{1'b0,partial[35:34]};
endmodule
