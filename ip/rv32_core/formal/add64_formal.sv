module add64_formal;
    (* anyconst *) reg [63:0] a,b;
    (* anyconst *) reg cin;
    wire [63:0] sum;
    rv32_add64 dut (.a(a),.b(b),.cin(cin),.sum(sum));
    always @* assert(sum==a+b+cin);
endmodule
