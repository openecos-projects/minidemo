// Radix-4 Booth encoding and balanced 3:2 Wallace compression.
// Each negative row uses inversion plus a separate correction bit: there is
// no carry-propagating adder in the partial-product generation or tree.
module rv32_booth_wallace (
    input logic clk,reset,start,consume,
    input logic [31:0] a,b,
    input logic signed_a,signed_b,
    output logic ready,
    output logic [63:0] result
);
    typedef enum logic [2:0] {IDLE,BOOTH,WALLACE,FINAL,DONE} state_t;
    state_t state;
    logic [31:0] operand_a,operand_b;
    logic sa,sb;
    wire [63:0] multiplicand={{32{sa && operand_a[31]}},operand_a};
    wire [34:0] multiplier_bits={{2{sb && operand_b[31]}},operand_b,1'b0};
    wire [63:0] rows[18],level1[12],level2[8],level3[6],level4[4],level5[3],level6[2];
    logic [63:0] stage1[8],sum_row,carry_row;
    wire [16:0] negative;
    for(genvar n=0;n<17;n=n+1)begin: encode
        wire [2:0] code=multiplier_bits[n*2+:3];
        wire one=code==1 || code==2 || code==5 || code==6;
        wire two=code==3 || code==4;
        wire [63:0] magnitude=({64{one}}&multiplicand)|({64{two}}&(multiplicand<<1));
        assign negative[n]=code[2] && code!=7;
        assign rows[n]=(magnitude^{64{negative[n]}})<<(n*2);
    end
    for(genvar bitnum=0;bitnum<64;bitnum=bitnum+1)begin: corrections
        if(bitnum<=32 && (bitnum%2)==0)begin: correction_bit
            assign rows[17][bitnum]=negative[bitnum/2];
        end
        else begin: constant_bit
            assign rows[17][bitnum]=0;
        end
    end
    for(genvar n=0;n<6;n=n+1)begin: compress1
        assign level1[2*n]=rows[3*n]^rows[3*n+1]^rows[3*n+2];
        assign level1[2*n+1]=((rows[3*n]&rows[3*n+1])|(rows[3*n]&rows[3*n+2])|(rows[3*n+1]&rows[3*n+2]))<<1;
    end
    for(genvar n=0;n<4;n=n+1)begin: compress2
        assign level2[2*n]=level1[3*n]^level1[3*n+1]^level1[3*n+2];
        assign level2[2*n+1]=((level1[3*n]&level1[3*n+1])|(level1[3*n]&level1[3*n+2])|(level1[3*n+1]&level1[3*n+2]))<<1;
    end
    for(genvar n=0;n<2;n=n+1)begin: compress3
        assign level3[2*n]=stage1[3*n]^stage1[3*n+1]^stage1[3*n+2];
        assign level3[2*n+1]=((stage1[3*n]&stage1[3*n+1])|(stage1[3*n]&stage1[3*n+2])|(stage1[3*n+1]&stage1[3*n+2]))<<1;
    end
    assign level3[4]=stage1[6];assign level3[5]=stage1[7];
    for(genvar n=0;n<2;n=n+1)begin: compress4
        assign level4[2*n]=level3[3*n]^level3[3*n+1]^level3[3*n+2];
        assign level4[2*n+1]=((level3[3*n]&level3[3*n+1])|(level3[3*n]&level3[3*n+2])|(level3[3*n+1]&level3[3*n+2]))<<1;
    end
    assign level5[0]=level4[0]^level4[1]^level4[2];
    assign level5[1]=((level4[0]&level4[1])|(level4[0]&level4[2])|(level4[1]&level4[2]))<<1;
    assign level5[2]=level4[3];
    assign level6[0]=level5[0]^level5[1]^level5[2];
    assign level6[1]=((level5[0]&level5[1])|(level5[0]&level5[2])|(level5[1]&level5[2]))<<1;
    wire [63:0] product;
    rv32_add64 final_adder(.a(sum_row),.b(carry_row),.cin(1'b0),.sum(product));
    assign ready=state==DONE;
    always_ff @(posedge clk)begin
        if(reset)begin state<=IDLE;result<=0;end
        else case(state)
            IDLE:if(start)begin operand_a<=a;operand_b<=b;sa<=signed_a;sb<=signed_b;state<=BOOTH;end
            BOOTH:begin
                for(integer n=0;n<8;n=n+1)stage1[n]<=level2[n];
                state<=WALLACE;
            end
            WALLACE:begin sum_row<=level6[0];carry_row<=level6[1];state<=FINAL;end
            FINAL:begin result<=product;state<=DONE;end
            DONE:if(consume)state<=IDLE;
            default:state<=IDLE;
        endcase
    end
endmodule
