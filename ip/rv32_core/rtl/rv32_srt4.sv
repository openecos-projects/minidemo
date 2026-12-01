// Radix-4 SRT with exact signed quotient-digit selection {-2,-1,0,1,2}.
// Normalize D into [2^31,2^32); R is nonredundant and |2R| <= D.
// Selection rounds (4R + next two dividend bits)/D to the nearest allowed
// digit. Positive/negative quotient streams avoid carry propagation per step.
module rv32_srt4 (
    input logic clk,reset,start,consume,
    input logic [31:0] a,b,
    input logic is_signed,want_remainder,
    output logic ready,
    output logic [31:0] result
);
    typedef enum logic [3:0] {IDLE,ABS,NORMALIZE,INITIAL,DIVIDE,CORRECT,SIGN,DONE} state_t;
    state_t state;
    logic [31:0] operand_a,operand_b,magnitude_a,magnitude_b;
    logic a_negative,b_negative,quotient_negative,remainder_negative,remainder_op;
    logic [4:0] shift;
    logic [3:0] iteration;
    logic [31:0] divisor,dividend_high,dividend_low,q_positive,q_negative;
    logic signed [35:0] partial;
    logic [35:0] half_threshold,three_half_threshold,half_minus_one,three_half_minus_one;
    logic [31:0] unsigned_quotient,unsigned_remainder;
    wire [31:0] abs_a,abs_b;
    rv32_add32 a_abs(.a(operand_a^{32{a_negative}}),.b(32'b0),.cin(a_negative),.sum(abs_a));
    rv32_add32 b_abs(.a(operand_b^{32{b_negative}}),.b(32'b0),.cin(b_negative),.sum(abs_b));
    function automatic [4:0] clz32(input [31:0] value);
        reg [31:0] v;
        begin
            v=value;clz32=0;
            if(v[31:16]==0)begin clz32=clz32+16;v=v<<16;end
            if(v[31:24]==0)begin clz32=clz32+8;v=v<<8;end
            if(v[31:28]==0)begin clz32=clz32+4;v=v<<4;end
            if(v[31:30]==0)begin clz32=clz32+2;v=v<<2;end
            if(v[31]==0)clz32=clz32+1;
        end
    endfunction
    wire [4:0] normalize_shift=clz32(magnitude_b);
    wire [31:0] normalized_divisor=magnitude_b<<normalize_shift;
    wire [63:0] normalized_dividend={32'b0,magnitude_a}<<normalize_shift;
    wire [35:0] divisor_ext={4'b0,divisor};
    wire [35:0] initial_difference={4'b0,dividend_high}-divisor_ext;
    wire initial_negative={3'b0,dividend_high,1'b0}>=divisor_ext;
    wire signed [2:0] digit;
    // Keep the truncated magnitude explicit: a sized unary-minus cast inside
    // this concatenation is mis-sized by the Yosys 0.60 Verilog frontend.
    wire [2:0] negative_digit=-digit;
    wire [35:0] next_partial;
    rv32_srt_step step_unit(
        .partial(partial),.next_bits(dividend_low[31:30]),.divisor(divisor),
        .half_threshold(half_threshold),.three_half_threshold(three_half_threshold),
        .half_minus_one(half_minus_one),.three_half_minus_one(three_half_minus_one),
        .digit(digit),.next_partial(next_partial)
    );
    wire [31:0] corrected_quotient;
    wire [35:0] corrected_remainder;
    rv32_add32 q_correct(.a(q_positive),.b(~q_negative),.cin(!partial[35]),.sum(corrected_quotient));
    rv32_add36 r_correct(.a(partial),.b(divisor_ext&{36{partial[35]}}),.cin(1'b0),.sum(corrected_remainder));
    wire [31:0] magnitude_result=remainder_op ? unsigned_remainder : unsigned_quotient;
    wire negative_result=remainder_op ? remainder_negative : quotient_negative;
    wire [31:0] signed_result;
    rv32_add32 result_sign(.a(magnitude_result^{32{negative_result}}),.b(32'b0),.cin(negative_result),.sum(signed_result));
    assign ready=state==DONE;
    always_ff @(posedge clk)begin
        if(reset)begin state<=IDLE;result<=0;end
        else case(state)
            IDLE:if(start)begin
                operand_a<=a;operand_b<=b;a_negative<=is_signed&&a[31];b_negative<=is_signed&&b[31];
                quotient_negative<=is_signed&&(a[31]^b[31]);remainder_negative<=is_signed&&a[31];
                remainder_op<=want_remainder;
                if(b==0)begin result<=want_remainder ? a : 32'hffffffff;state<=DONE;end
                else state<=ABS;
            end
            ABS:begin magnitude_a<=abs_a;magnitude_b<=abs_b;state<=NORMALIZE;end
            NORMALIZE:begin
                shift<=normalize_shift;divisor<=normalized_divisor;
                dividend_high<=normalized_dividend[63:32];dividend_low<=normalized_dividend[31:0];
                if(magnitude_a<magnitude_b)begin unsigned_quotient<=0;unsigned_remainder<=magnitude_a;state<=SIGN;end
                else state<=INITIAL;
            end
            INITIAL:begin
                partial<=initial_negative ? initial_difference : {4'b0,dividend_high};
                q_positive<={31'b0,initial_negative};q_negative<=0;iteration<=0;
                half_threshold<=({4'b0,divisor}+1)>>1;
                three_half_threshold<=divisor_ext+(({4'b0,divisor}+1)>>1);
                half_minus_one<=({4'b0,divisor}-1)>>1;
                three_half_minus_one<=divisor_ext+(({4'b0,divisor}-1)>>1);
                state<=DIVIDE;
            end
            DIVIDE:begin
                partial<=next_partial;dividend_low<=dividend_low<<2;
                q_positive<={q_positive[29:0],digit>0 ? digit[1:0] : 2'b0};
                q_negative<={q_negative[29:0],digit<0 ? negative_digit[1:0] : 2'b0};
                iteration<=iteration+1'b1;
                if(iteration==15)state<=CORRECT;
            end
            CORRECT:begin
                unsigned_quotient<=corrected_quotient;
                unsigned_remainder<=corrected_remainder[31:0]>>shift;state<=SIGN;
            end
            SIGN:begin result<=signed_result;state<=DONE;end
            DONE:if(consume)state<=IDLE;
            default:state<=IDLE;
        endcase
    end
    wire unused_correction=&{1'b0,corrected_remainder[35:32],partial[35:34],negative_digit[2]};
`ifndef SYNTHESIS
    always @(posedge clk)if(!reset && state==DIVIDE)begin
        assert(divisor[31]);
        assert(($signed(partial)<<<1)<=$signed(divisor_ext));
        assert(($signed(partial)<<<1)>=-$signed(divisor_ext));
    end
`endif
endmodule
