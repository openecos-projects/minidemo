// Functional adapter for Verilator, fixed to the tc_io.sv configuration.
// Full vendor transistor model remains in lib/vendor/icsIOA_N55_3P3.v.
// Functional behavior is checked against the vendor model for four-state I/O.
module P65_1233_PBMUX (
    output wire C,
    inout wire A, PAD,
    input wire IE, CS, I, OE, OD, PU, PD, DS0, DS1
);
    bufif1 (PAD, I, OE);
    and (C, PAD, IE);
    always @* begin
        if (OD !== 1'b0 || PU !== 1'b0 || PD !== 1'b0 ||
            DS0 !== 1'b0 || DS1 !== 1'b1)
            $fatal(1, "PBMUX adapter only supports OD/pulls off and 8mA drive");
        if (CS !== 1'b0 && CS !== 1'b1)
            $fatal(1, "PBMUX adapter requires a known CMOS/Schmitt input selection");
    end
endmodule
