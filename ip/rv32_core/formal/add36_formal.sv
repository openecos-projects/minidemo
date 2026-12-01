module add36_formal;
    (* anyconst *) reg [35:0] a,b;
    (* anyconst *) reg cin;
    wire [35:0] sum;
    rv32_add36 dut (.a(a),.b(b),.cin(cin),.sum(sum));
    always @* assert(sum==a+b+cin);
endmodule
