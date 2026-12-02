// Verification-only properties appended to an exact copy of the SRT RTL.
// Conditional lemmas assert implications; they impose no operand assumptions.
generate
if(FORMAL_PART==0)begin: formal_absolute
    always @*begin
        assert(abs_a==(a_negative ? -operand_a : operand_a));
        assert(abs_b==(b_negative ? -operand_b : operand_b));
        assert(signed_result==(negative_result ? -magnitude_result : magnitude_result));
    end
end
if(FORMAL_PART==1)begin: formal_normalize
    always @*if(magnitude_b!=0)begin
        assert(normalized_divisor[31]);
        assert(({32'b0,normalized_divisor}>>normalize_shift)=={32'b0,magnitude_b});
        assert((normalized_dividend>>normalize_shift)=={32'b0,magnitude_a});
        assert(normalized_dividend[63:32]<normalized_divisor);
    end
end
if(FORMAL_PART==2)begin: formal_initial
    wire signed [39:0] init_r=initial_negative ? {{4{initial_difference[35]}},initial_difference} : {8'b0,dividend_high};
    wire signed [39:0] init_d={8'b0,divisor};
    always @*if(divisor[31] && dividend_high<divisor)begin
        assert(init_r+(initial_negative ? init_d : 40'sd0)==$signed({8'b0,dividend_high}));
        assert(2*init_r>=-init_d && 2*init_r<=init_d);
    end
end
if(FORMAL_PART==3)begin: formal_correct
    wire signed [39:0] r_ext={{4{partial[35]}},partial};
    wire signed [39:0] d_ext={8'b0,divisor};
    always @*if(divisor[31] && 2*r_ext>=-d_ext && 2*r_ext<=d_ext)begin
        assert(corrected_quotient==q_positive-q_negative-(partial[35] ? 32'd1 : 32'd0));
        assert({4'b0,corrected_remainder}==r_ext+(partial[35] ? d_ext : 40'sd0));
        assert(corrected_remainder<divisor_ext);
        assert(corrected_remainder[35:32]==0);
    end
end
if(FORMAL_PART==4)begin: formal_sequence
    reg formal_initialized=0;
    reg [31:0] formal_a,formal_b,formal_ma,formal_mb;
    reg formal_sa,formal_sb,formal_rem;
    reg [5:0] formal_steps;
    reg signed [35:0] formal_q;
    reg signed [71:0] formal_scaled;
    reg [63:0] formal_processed;
    reg [31:0] formal_uq,formal_ur,formal_result;
    reg formal_aborted=0,formal_held;
    reg [3:0] formal_seen_digits;

    wire [63:0] formal_normalized={32'b0,formal_ma}<<shift;
    wire signed [71:0] formal_d={40'b0,divisor};
    wire signed [71:0] formal_r={{36{partial[35]}},partial};
    wire signed [71:0] formal_bound=(72'sd2<<(formal_steps*2))-1;
    wire signed [71:0] formal_scaled_bound=((72'sd2<<(formal_steps*2))-1)<<32;
    wire signed [71:0] formal_digit_product=digit==2 ? formal_d*2 : digit==1 ? formal_d :
        digit==-1 ? -formal_d : digit==-2 ? -formal_d*2 : 72'sd0;
    always @(posedge clk)begin
        formal_initialized<=1;
        if(!formal_initialized)assume(reset);
        if(reset)begin formal_steps<=0;formal_q<=0;formal_scaled<=0;formal_processed<=0;formal_result<=0;formal_held<=0;formal_seen_digits<=0;end
        else begin
            if(state==IDLE && start)begin
                formal_a<=a;formal_b<=b;formal_sa<=is_signed&&a[31];formal_sb<=is_signed&&b[31];formal_rem<=want_remainder;
                formal_ma<=is_signed && a[31] ? -a : a;
                formal_mb<=is_signed && b[31] ? -b : b;
                formal_result<=want_remainder ? a : 32'hffffffff;
                formal_held<=0;formal_seen_digits<=0;
            end
            if(state==NORMALIZE && formal_ma<formal_mb)begin formal_uq<=0;formal_ur<=formal_ma;end
            if(state==CORRECT)begin
                formal_uq<=formal_q[31:0]-(partial[35] ? 32'd1 : 32'd0);
                formal_ur<=32'((formal_r+(partial[35] ? formal_d : 72'sd0))>>shift);
            end
            if(state==SIGN)begin
                if(formal_rem)formal_result<=formal_sa ? -formal_ur : formal_ur;
                else formal_result<=(formal_sa^formal_sb) ? -formal_uq : formal_uq;
            end
            if(state==DONE && !consume)formal_held<=1;
            if(state==DIVIDE)begin
                if(digit==-2)formal_seen_digits[0]<=1;
                if(digit==-1)formal_seen_digits[1]<=1;
                if(digit==1)formal_seen_digits[2]<=1;
                if(digit==2)formal_seen_digits[3]<=1;
            end
            if(state==INITIAL)begin
                formal_steps<=0;formal_q<=initial_negative ? 36'sd1 : 36'sd0;
                formal_scaled<=initial_negative ? formal_d : 72'sd0;
                formal_processed<={32'b0,dividend_high};
            end
            if(state==DIVIDE)begin
                formal_steps<=formal_steps+1'b1;
                formal_q<=formal_q*4+{{33{digit[2]}},digit};
                formal_scaled<=formal_scaled*4+formal_digit_product;
                formal_processed<=(formal_processed<<2)+{62'b0,dividend_low[31:30]};
            end
        end
        if(formal_initialized)begin
            assert(state<=DONE);
            if(state==SIGN)begin
                assert(unsigned_quotient==formal_uq);assert(unsigned_remainder==formal_ur);
                assert(unsigned_remainder<formal_mb);
            end
            if(state==DONE)begin
                assert(result==formal_result);
                if(formal_b==0)assert(result==(formal_rem ? formal_a : 32'hffffffff));
            end
            cover(ready && formal_b==0 && formal_rem);
            cover(ready && formal_b==0 && !formal_rem);
            cover(ready && formal_b!=0 && formal_ma<formal_mb);
            cover(ready && formal_a==32'h80000000 && formal_b==32'hffffffff && formal_sa && formal_sb && !formal_rem);
            cover(ready && formal_a==32'h80000000 && formal_b==32'hffffffff && formal_sa && formal_sb && formal_rem);
            cover(ready && formal_seen_digits[0]);
            cover(ready && formal_seen_digits[1]);
            cover(ready && formal_seen_digits[2]);
            cover(ready && formal_seen_digits[3]);
            cover(ready && formal_held && consume);
            cover(ready && formal_aborted);
            if(formal_initialized && reset && state!=IDLE && state!=DONE)formal_aborted<=1;
            if(state!=IDLE)begin
                assert(operand_a==formal_a && operand_b==formal_b);
                assert(formal_ma==(formal_sa ? -formal_a : formal_a));
                assert(formal_mb==(formal_sb ? -formal_b : formal_b));
                assert(a_negative==formal_sa && b_negative==formal_sb);
                assert(quotient_negative==(formal_sa^formal_sb));
                assert(remainder_negative==formal_sa && remainder_op==formal_rem);
            end
            if(state==ABS)begin assert(abs_a==formal_ma);assert(abs_b==formal_mb);end
            if(state>=NORMALIZE && state<=SIGN)begin
                assert(magnitude_a==formal_ma && magnitude_b==formal_mb);
                assert(formal_mb!=0);
            end
            if(state>=INITIAL && state<=CORRECT)begin
                assert(divisor[31]);
                assert(shift==clz32(formal_mb));
                assert({32'b0,divisor}==({32'b0,formal_mb}<<shift));
                assert(dividend_high==formal_normalized[63:32]);
                assert(dividend_high<divisor);
            end
            if(state==INITIAL)assert(dividend_low==formal_normalized[31:0]);
            if(state==DIVIDE || state==CORRECT)begin
                assert(half_threshold==(({4'b0,divisor}+1)>>1));
                assert(three_half_threshold==divisor_ext+(({4'b0,divisor}+1)>>1));
                assert(half_minus_one==(({4'b0,divisor}-1)>>1));
                assert(three_half_minus_one==divisor_ext+(({4'b0,divisor}-1)>>1));
                assert(formal_r*2>=-formal_d && formal_r*2<=formal_d);
                assert(formal_q[31:0]==q_positive-q_negative);
                assert($signed(formal_q)<=formal_bound && $signed(formal_q)>=-formal_bound);
                assert(formal_scaled<formal_scaled_bound && formal_scaled>-formal_scaled_bound);
                assert(formal_scaled+formal_r==$signed({8'b0,formal_processed}));
                assert((formal_scaled&((72'd1<<shift)-1))==0);
                assert(dividend_low==(formal_normalized[31:0]<<(formal_steps*2)));
                assert(formal_processed==(formal_normalized>>(32-formal_steps*2)));
                if(state==DIVIDE)begin
                    assert(formal_steps<16);assert(formal_steps=={2'b0,iteration});
                    assert(digit>=-2 && digit<=2);
                end
                else begin
                    assert(formal_steps==16);
                    assert((corrected_remainder&((36'd1<<shift)-1))==0);
                    assert(corrected_remainder<divisor_ext);
                    assert(corrected_remainder[35:32]==0);
                    assert(corrected_quotient==formal_q[31:0]-(partial[35] ? 32'd1 : 32'd0));
                end
            end
        end
    end
end
endgenerate
