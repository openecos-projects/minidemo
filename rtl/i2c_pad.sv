// Open-drain bidirectional pad; input receiver stays enabled during drive-low.
// No simulation-only storage or timing constructs; synthesize against IO Liberty.
module ecos_i2c_pad(input wire release_line,output wire sense,inout wire pad);
`ifdef PDK_CX55_CDG
    // CDG has no native OD input. A is permanently zero; OE releases the bus.
    (* keep, dont_touch = "true" *) PDBSDU u_pad (
        .PAD(pad),.OE(~release_line),.PU(1'b0),.PD(1'b0),.A(1'b0),
        .S0(1'b1),.S1(1'b1),.S2(1'b0),.C(sense),.IE(1'b1),.ST(1'b1)
    );
`else
    (* keep, dont_touch = "true" *) P65_1233_PBMUX u_pad (
        .C(sense),.A(),.PAD(pad),.IE(1'b1),.CS(1'b0),
        .I(release_line),.OE(1'b1),.OD(1'b1),
        .PU(1'b0),.PD(1'b0),.DS0(1'b0),.DS1(1'b1)
    );
`endif
endmodule
