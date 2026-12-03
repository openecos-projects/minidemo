// CX55 N55 open-drain bidirectional pad, input receiver always enabled.
// No simulation-only storage or timing constructs; synthesize against IO Liberty.
module ecos_i2c_pad(input wire release_line,output wire sense,inout wire pad);
    (* keep, dont_touch = "true" *) P65_1233_PBMUX u_pad (
        .C(sense),.A(),.PAD(pad),.IE(1'b1),.CS(1'b0),
        .I(release_line),.OE(1'b1),.OD(1'b1),
        .PU(1'b0),.PD(1'b0),.DS0(1'b0),.DS1(1'b1)
    );
endmodule
