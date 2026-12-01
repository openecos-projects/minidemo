module rv32_decode (
    input logic [31:0] insn,
    output logic [4:0] rs1, rs2, rd,
    output logic use_rs1, use_rs2, rd_write,
    output logic [31:0] immediate,
    output logic [3:0] alu_op,
    output logic [1:0] alu_a_sel,
    output logic alu_b_imm,
    output logic branch, jal, jalr,
    output logic load_op, store_op,
    output logic muldiv,
    output logic fence, fence_i, ecall, ebreak, mret, wfi, csr,
    output logic illegal
);
    wire [6:0] opcode = insn[6:0];
    wire [2:0] funct3 = insn[14:12];
    wire [6:0] funct7 = insn[31:25];
    assign rs1 = use_rs1 ? insn[19:15] : 5'b0;
    assign rs2 = use_rs2 ? insn[24:20] : 5'b0;
    assign rd = rd_write ? insn[11:7] : 5'b0;
    always_comb begin
        use_rs1=0; use_rs2=0; rd_write=0;
        immediate=0; alu_op=0; alu_a_sel=0; alu_b_imm=0;
        branch=0; jal=0; jalr=0; load_op=0; store_op=0;
        muldiv=0;
        fence=0; fence_i=0; ecall=0; ebreak=0; mret=0; wfi=0; csr=0;
        illegal=0;
        case (opcode)
            7'h37: begin // LUI
                immediate={insn[31:12],12'b0};
                alu_a_sel=2; alu_b_imm=1; rd_write=1;
            end
            7'h17: begin // AUIPC
                immediate={insn[31:12],12'b0};
                alu_a_sel=1; alu_b_imm=1; rd_write=1;
            end
            7'h6f: begin
                immediate={{11{insn[31]}},insn[31],insn[19:12],insn[20],insn[30:21],1'b0};
                jal=1; rd_write=1;
            end
            7'h67: begin
                immediate={{20{insn[31]}},insn[31:20]};
                jalr=1; rd_write=1; use_rs1=1;
                illegal=funct3!=0;
            end
            7'h63: begin
                immediate={{19{insn[31]}},insn[31],insn[7],insn[30:25],insn[11:8],1'b0};
                branch=1; use_rs1=1; use_rs2=1;
                illegal=funct3==2 || funct3==3;
            end
            7'h03: begin
                immediate={{20{insn[31]}},insn[31:20]};
                load_op=1; rd_write=1; use_rs1=1; alu_b_imm=1;
                illegal=funct3==3 || funct3==6 || funct3==7;
            end
            7'h23: begin
                immediate={{20{insn[31]}},insn[31:25],insn[11:7]};
                store_op=1; use_rs1=1; use_rs2=1; alu_b_imm=1;
                illegal=funct3>2;
            end
            7'h13, 7'h33: begin
                use_rs1=1; use_rs2=opcode==7'h33; rd_write=1;
                alu_b_imm=opcode==7'h13;
                immediate={{20{insn[31]}},insn[31:20]};
                case (funct3)
                    0: alu_op=(!alu_b_imm && insn[30]) ? 4'd1 : 4'd0;
                    1: alu_op=2;
                    2: alu_op=3;
                    3: alu_op=4;
                    4: alu_op=5;
                    5: alu_op=insn[30] ? 4'd7 : 4'd6;
                    6: alu_op=8;
                    7: alu_op=9;
                endcase
                if (!alu_b_imm) begin
                    muldiv=funct7==1;
                    illegal=funct7!=0 && funct7!=1 && !(funct7==7'h20 && (funct3==0 || funct3==5));
                end
                else if (funct3==1) illegal=funct7!=0;
                else if (funct3==5) illegal=funct7!=0 && funct7!=7'h20;
            end
            7'h0f: begin
                fence=funct3==0; fence_i=funct3==1;
                illegal=funct3!=0 && funct3!=1;
            end
            7'h73: begin
                if (funct3==0) begin
                    ecall=insn==32'h00000073;
                    ebreak=insn==32'h00100073;
                    mret=insn==32'h30200073;
                    wfi=insn==32'h10500073;
                    illegal=!(ecall || ebreak || mret || wfi);
                end else begin
                    csr=funct3!=4; rd_write=1; use_rs1=!funct3[2];
                    immediate={27'b0,insn[19:15]};
                    illegal=!csr;
                end
            end
            default: illegal=1;
        endcase
    end
endmodule
