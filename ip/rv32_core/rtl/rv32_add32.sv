// Four-bit local carry groups with a balanced parallel prefix tree.
module rv32_add32 (
    input logic [31:0] a,b,
    input logic cin,
    output logic [31:0] sum
);
    wire [31:0] p=a^b,g=a&b;
    (* keep *) wire [7:0] gp[0:3] /* verilator split_var */;
    (* keep *) wire [7:0] gg[0:3] /* verilator split_var */;
    wire [8:0] c;
    assign c[0]=cin;
    for(genvar n=0;n<8;n=n+1)begin: local_group
        localparam B=4*n;
        assign gp[0][n]=&p[B+:4];
        assign gg[0][n]=g[B+3] | (p[B+3]&g[B+2]) |
            (p[B+3]&p[B+2]&g[B+1]) | (p[B+3]&p[B+2]&p[B+1]&g[B]);
        assign c[n+1]=gg[3][n] | (gp[3][n]&cin);
        wire c1=g[B] | (p[B]&c[n]);
        wire c2=g[B+1] | (p[B+1]&g[B]) | (p[B+1]&p[B]&c[n]);
        wire c3=g[B+2] | (p[B+2]&g[B+1]) | (p[B+2]&p[B+1]&g[B]) |
            (p[B+2]&p[B+1]&p[B]&c[n]);
        assign sum[B+:4]=p[B+:4]^{c3,c2,c1,c[n]};
    end
    for(genvar level=0;level<3;level=level+1)begin: prefix
        for(genvar n=0;n<8;n=n+1)begin: node
            if(n>=(1<<level))begin: combine
                assign gp[level+1][n]=gp[level][n]&gp[level][n-(1<<level)];
                assign gg[level+1][n]=gg[level][n] | (gp[level][n]&gg[level][n-(1<<level)]);
            end else begin: pass_through
                assign gp[level+1][n]=gp[level][n];
                assign gg[level+1][n]=gg[level][n];
            end
        end
    end
    wire unused_carry=c[8];
endmodule
