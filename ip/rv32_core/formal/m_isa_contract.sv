// Mathematical result interface for the actual Booth/SRT proof contracts.
// This is a specification, never a replacement in a production RTL filelist.
// Proving this module against RVFI does not prove the arithmetic engines.
module m_isa_contract(
    input wire [31:0] a,b,
    input wire [2:0] operation,
    output wire [31:0] result
);
    wire sa=operation==1 || operation==2;
    wire sb=operation==1;
    wire [63:0] extended_a={{32{sa && a[31]}},a};
    wire [63:0] extended_b={{32{sb && b[31]}},b};
    wire [63:0] product=extended_a*extended_b;
    wire na=!operation[0] && a[31],nb=!operation[0] && b[31];
    wire [31:0] ma=na ? -a:a,mb=nb ? -b:b;
    wire [31:0] uq=ma/mb,ur=ma%mb;
    wire [31:0] signed_q=(na^nb) ? -uq:uq;
    wire [31:0] signed_r=na ? -ur:ur;
    wire [31:0] division=b==0 ? (operation[1] ? a:32'hffffffff) :
        operation[1] ? signed_r:signed_q;
    assign result=operation[2] ? division : operation==0 ? product[31:0]:product[63:32];
endmodule
