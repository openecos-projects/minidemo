// Four-bit local groups with parallel group carries.
module rv32_add64 (
    input logic [63:0] a, b,
    input logic cin,
    output logic [63:0] sum
);
    wire [63:0] p=a^b, g=a&b;
    wire [15:0] gp, gg;
    wire [16:0] c;
    assign c[0]=cin;
    for (genvar blocknum=0;blocknum<16;blocknum=blocknum+1) begin: blocks
        localparam integer B=blocknum*4;
        assign gp[blocknum]=&p[B+:4];
        assign gg[blocknum]=g[B+3] | (p[B+3]&g[B+2]) |
            (p[B+3]&p[B+2]&g[B+1]) | (p[B+3]&p[B+2]&p[B+1]&g[B]);
        wire [blocknum:0] terms;
        for (genvar prior=0;prior<=blocknum;prior=prior+1) begin: groups
            if (prior==blocknum) begin: current_group
                assign terms[prior]=gg[prior];
            end else begin: earlier_group
                assign terms[prior]=gg[prior] & (&gp[blocknum:prior+1]);
            end
        end
        assign c[blocknum+1]=(|terms) | (cin & (&gp[blocknum:0]));
        wire c1=g[B] | (p[B]&c[blocknum]);
        wire c2=g[B+1] | (p[B+1]&g[B]) | (p[B+1]&p[B]&c[blocknum]);
        wire c3=g[B+2] | (p[B+2]&g[B+1]) | (p[B+2]&p[B+1]&g[B]) |
            (p[B+2]&p[B+1]&p[B]&c[blocknum]);
        assign sum[B+:4]=p[B+:4]^{c3,c2,c1,c[blocknum]};
    end
    wire unused_carry=c[16];
endmodule
