module add32_formal;
    (* anyconst *) reg [31:0] a,b;
    (* anyconst *) reg cin;
    wire [31:0] sum;
    rv32_add32 dut (.a(a),.b(b),.cin(cin),.sum(sum));
    always @* assert(sum==a+b+cin);
endmodule
