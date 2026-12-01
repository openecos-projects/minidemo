// RV32C integer encodings; F/D and Zc extensions are not implemented.
module rv32_decompress (
    input logic [15:0] c,
    output logic [31:0] expanded,
    output logic illegal
);
    wire [4:0] rd=c[11:7],rs2=c[6:2],rp={2'b01,c[9:7]},sp={2'b01,c[4:2]};
    wire [11:0] imm6={{6{c[12]}},c[12],c[6:2]};
    wire [20:0] jump_imm={{9{c[12]}},c[12],c[8],c[10:9],c[6],c[7],c[2],c[11],c[5:3],1'b0};
    wire [12:0] branch_imm={{4{c[12]}},c[12],c[6:5],c[2],c[11:10],c[4:3],1'b0};
    wire [11:0] word_imm={5'b0,c[5],c[12:10],c[6],2'b0};
    wire [11:0] sp_imm={{2{c[12]}},c[12],c[4:3],c[5],c[2],c[6],4'b0};
    function automatic [31:0] iword(input [6:0] opcode,input [4:0] dest,input [2:0] f3,input [4:0] src,input [11:0] imm);
        iword={imm,src,f3,dest,opcode};
    endfunction
    function automatic [31:0] rword(input [4:0] dest,input [2:0] f3,input [4:0] a,input [4:0] b,input [6:0] f7);
        rword={f7,b,a,f3,dest,7'h33};
    endfunction
    function automatic [31:0] sword(input [4:0] a,input [4:0] b,input [11:0] imm);
        sword={imm[11:5],b,a,3'b010,imm[4:0],7'h23};
    endfunction
    function automatic [31:0] jword(input [4:0] dest,input [20:1] imm);
        jword={imm[20],imm[10:1],imm[11],imm[19:12],dest,7'h6f};
    endfunction
    function automatic [31:0] bword(input [4:0] a,input neq,input [12:1] imm);
        bword={imm[12],imm[10:5],5'b0,a,2'b00,neq,imm[4:1],imm[11],7'h63};
    endfunction
    wire unused_low = &{1'b0,jump_imm[0],branch_imm[0]};
    always_comb begin
        expanded=32'h00000013;illegal=0;
        case(c[1:0])
            0:case(c[15:13])
                0:begin
                    expanded=iword(7'h13,sp,0,2,{2'b0,c[10:7],c[12:11],c[5],c[6],2'b0});
                    illegal=c[12:5]==0;
                end
                2:expanded=iword(7'h03,sp,2,rp,word_imm);
                6:expanded=sword(rp,sp,word_imm);
                default:illegal=1;
            endcase
            1:case(c[15:13])
                0:expanded=iword(7'h13,rd,0,rd,imm6);
                1:expanded=jword(1,jump_imm[20:1]);
                2:expanded=iword(7'h13,rd,0,0,imm6);
                3:begin
                    if(rd==2)begin expanded=iword(7'h13,2,0,2,sp_imm);illegal=sp_imm==0;end
                    else begin expanded={{14{c[12]}},c[12],c[6:2],rd,7'h37};illegal=imm6==0;end
                end
                4:case(c[11:10])
                    0,1:begin
                        expanded=iword(7'h13,rp,5,rp,{1'b0,c[10],5'b0,c[6:2]});
                        illegal=c[12];
                    end
                    2:expanded=iword(7'h13,rp,7,rp,imm6);
                    3:begin
                        case(c[6:5])
                            0:expanded=rword(rp,0,rp,sp,7'h20);
                            1:expanded=rword(rp,4,rp,sp,0);
                            2:expanded=rword(rp,6,rp,sp,0);
                            3:expanded=rword(rp,7,rp,sp,0);
                        endcase
                        illegal=c[12];
                    end
                endcase
                5:expanded=jword(0,jump_imm[20:1]);
                6,7:expanded=bword(rp,c[13],branch_imm[12:1]);
            endcase
            2:case(c[15:13])
                0:begin expanded=iword(7'h13,rd,1,rd,{7'b0,c[6:2]});illegal=c[12];end
                2:begin
                    expanded=iword(7'h03,rd,2,2,{4'b0,c[3:2],c[12],c[6:4],2'b0});
                    illegal=rd==0;
                end
                4:begin
                    if(!c[12])begin
                        if(rs2==0)begin expanded=iword(7'h67,0,0,rd,0);illegal=rd==0;end
                        else expanded=rword(rd,0,0,rs2,0);
                    end else begin
                        if(rs2==0)expanded=rd==0 ? 32'h00100073 : iword(7'h67,1,0,rd,0);
                        else expanded=rword(rd,0,rd,rs2,0);
                    end
                end
                6:expanded=sword(2,rs2,{4'b0,c[8:7],c[12:9],2'b0});
                default:illegal=1;
            endcase
            default:illegal=1;
        endcase
    end
endmodule
