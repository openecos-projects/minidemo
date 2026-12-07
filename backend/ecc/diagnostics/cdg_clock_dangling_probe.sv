// Negative control: identical IO modes, but a dangling receiver net is retained.
module cdg_clock_probe(input wire clk, input wire reset, output wire spi_sck);
    wire core_clk, core_reset;
    (* keep = 1 *) wire unused_receiver;
    reg divided_clock;
    always @(posedge core_clk or posedge core_reset)
        if (core_reset) divided_clock <= 1'b0;
        else divided_clock <= ~divided_clock;

    PDBSDU u_clk_pad (
        .PAD(clk), .C(core_clk), .A(1'b0), .IE(1'b1), .OE(1'b0),
        .PU(1'b0), .PD(1'b0), .ST(1'b1), .S0(1'b1), .S1(1'b1), .S2(1'b0)
    );
    PDBSDU u_reset_pad (
        .PAD(reset), .C(core_reset), .A(1'b0), .IE(1'b1), .OE(1'b0),
        .PU(1'b0), .PD(1'b0), .ST(1'b1), .S0(1'b1), .S1(1'b1), .S2(1'b0)
    );
    PDBSDU u_spi_sck_pad (
        .PAD(spi_sck), .C(unused_receiver), .A(divided_clock), .IE(1'b0), .OE(1'b1),
        .PU(1'b0), .PD(1'b0), .ST(1'b1), .S0(1'b1), .S1(1'b1), .S2(1'b0)
    );
endmodule
