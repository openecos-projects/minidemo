// Digital adapter for Verilator; checked against the unmodified CDG switch model.
// Supported integration: pulls off, S2:S1:S0=011 (8mA), known ST selection.
// Analog slew, hysteresis, supply/ESD behavior require physical characterization.
module PDBSDU (
    inout wire PAD,
    input wire OE, PU, PD, A, S0, S1, S2,
    output wire C,
    input wire IE, ST
);
    bufif1 (PAD, A, OE);
    and (C, PAD, IE);
    always @* begin
        if (PU !== 1'b0 || PD !== 1'b0 || {S2,S1,S0} !== 3'b011)
            $fatal(1, "CDG adapter requires pulls off and 8mA drive");
        if (ST !== 1'b0 && ST !== 1'b1)
            $fatal(1, "CDG adapter requires known CMOS/Schmitt input selection");
    end
endmodule
