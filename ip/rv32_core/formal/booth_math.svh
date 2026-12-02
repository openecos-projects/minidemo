// Verification-only observations appended inside the actual multiplier module.
// FORMAL_PART selects a lemma. No functional statement is replaced or cut.
generate
if (FORMAL_PART==0) begin: formal_recoding
    wire signed [63:0] digits[17];
    wire [63:0] subtotal[18];
    assign subtotal[0]=0;
    for(genvar k=0;k<17;k=k+1)begin: digit
        wire [2:0] code=multiplier_bits[k*2+:3];
        assign digits[k]=code==1 || code==2 ? 64'sd1 : code==3 ? 64'sd2 :
            code==4 ? -64'sd2 : code==5 || code==6 ? -64'sd1 : 64'sd0;
        assign subtotal[k+1]=subtotal[k]+(digits[k]<<(2*k));
    end
    always @* begin
        assert(subtotal[17]=={{32{sb && operand_b[31]}},operand_b});
        assert(multiplicand=={{32{sa && operand_a[31]}},operand_a});
    end
end
if (FORMAL_PART==1) begin: formal_rows
    wire [63:0] correction[18];
    assign correction[0]=0;
    for(genvar k=0;k<17;k=k+1)begin: row
        wire [2:0] code=multiplier_bits[k*2+:3];
        wire [63:0] expected=code==1 || code==2 ? multiplicand : code==3 ? multiplicand<<1 :
            code==4 ? -(multiplicand<<1) : code==5 || code==6 ? -multiplicand : 64'b0;
        wire [63:0] fixup={63'b0,negative[k]}<<(2*k);
        assign correction[k+1]=correction[k]+fixup;
        always @* assert(rows[k]+fixup==(expected<<(2*k)));
    end
    always @* assert(rows[17]==correction[17]);
end
if (FORMAL_PART==2) begin: formal_level1
    for(genvar k=0;k<6;k=k+1)
        always @* assert(level1[2*k]+level1[2*k+1]==rows[3*k]+rows[3*k+1]+rows[3*k+2]);
end
if (FORMAL_PART==3) begin: formal_level2
    for(genvar k=0;k<4;k=k+1)
        always @* assert(level2[2*k]+level2[2*k+1]==level1[3*k]+level1[3*k+1]+level1[3*k+2]);
end
if (FORMAL_PART==4) begin: formal_level3
    for(genvar k=0;k<2;k=k+1)
        always @* assert(level3[2*k]+level3[2*k+1]==stage1[3*k]+stage1[3*k+1]+stage1[3*k+2]);
    always @* begin assert(level3[4]==stage1[6]);assert(level3[5]==stage1[7]);end
end
if (FORMAL_PART==5) begin: formal_level4
    for(genvar k=0;k<2;k=k+1)
        always @* assert(level4[2*k]+level4[2*k+1]==level3[3*k]+level3[3*k+1]+level3[3*k+2]);
end
if (FORMAL_PART==6) begin: formal_level5
    always @* begin
        assert(level5[0]+level5[1]==level4[0]+level4[1]+level4[2]);
        assert(level5[2]==level4[3]);
    end
end
if (FORMAL_PART==7) begin: formal_level6
    always @* assert(level6[0]+level6[1]==level5[0]+level5[1]+level5[2]);
end
if (FORMAL_PART==8) begin: formal_final
    always @* assert(product==sum_row+carry_row);
end
if (FORMAL_PART==9) begin: formal_transfer
    reg initialized=0;
    reg [2:0] phase;
    reg [31:0] expected_a,expected_b;
    reg expected_sa,expected_sb;
    reg [63:0] captured_stage1[8],captured_sum,captured_carry,captured_result;
    reg stalled;
    reg aborted=0;
    always @(posedge clk)begin
        initialized<=1;
        if(!initialized)assume(reset);
        if(initialized)begin
            assert(ready==(phase==4));
            case(phase)
                0:assert(state==IDLE);
                1:assert(state==BOOTH);
                2:assert(state==WALLACE);
                3:assert(state==FINAL);
                4:assert(state==DONE);
                default:assert(0);
            endcase
            if(phase!=0)begin
                assert(operand_a==expected_a);assert(operand_b==expected_b);
                assert(sa==expected_sa);assert(sb==expected_sb);
            end
            if(phase>=2)for(integer k=0;k<8;k=k+1)assert(stage1[k]==captured_stage1[k]);
            if(phase>=3)begin assert(sum_row==captured_sum);assert(carry_row==captured_carry);end
            if(phase==4)assert(result==captured_result);
            if($past(reset))begin assert(!ready);assert(result==0);end
            if($past(ready && !consume && !reset))begin assert(ready);assert(result==$past(result));end
            cover(ready && !expected_sa && !expected_sb);
            cover(ready && expected_sa && !expected_sb);
            cover(ready && !expected_sa && expected_sb);
            cover(ready && expected_sa && expected_sb);
            cover(ready && expected_a==32'h80000000 && expected_b==32'hffffffff && expected_sa && expected_sb);
            cover(ready && stalled && consume);
            cover(ready && aborted);
        end
        if(reset)begin phase<=0;stalled<=0;end
        else begin
            case(phase)
                0:if(start)begin
                    phase<=1;expected_a<=a;expected_b<=b;expected_sa<=signed_a;expected_sb<=signed_b;
                    stalled<=0;
                end
                1:begin
                    for(integer k=0;k<8;k=k+1)captured_stage1[k]<=level2[k];
                    phase<=2;
                end
                2:begin captured_sum<=level6[0];captured_carry<=level6[1];phase<=3;end
                3:begin captured_result<=product;phase<=4;end
                4:begin
                    if(!consume)stalled<=1;
                    else phase<=0;
                end
                default:phase<=0;
            endcase
        end
        if(initialized && reset && phase!=0 && phase!=4)aborted<=1;
    end
end
endgenerate
