// Push-pull GPIO: receiver stays on for external sensing and readback.
module ecos_gpio_pad(input wire data,enable,output wire sense,inout wire pad);
`ifdef PDK_CX55_CDG
    (* keep, dont_touch="true" *) PDBSDU u_pad (
        .PAD(pad),.OE(enable),.PU(1'b0),.PD(1'b0),.A(data),
        .S0(1'b1),.S1(1'b1),.S2(1'b0),.C(sense),.IE(1'b1),.ST(1'b0)
    );
`else
    wire analog_unused;
    (* keep, dont_touch="true" *) P65_1233_PBMUX u_pad (
        .C(sense),.A(analog_unused),.PAD(pad),.IE(1'b1),.CS(1'b1),.I(data),.OE(enable),.OD(1'b0),
        .PU(1'b0),.PD(1'b0),.DS0(1'b0),.DS1(1'b1)
    );
`endif
endmodule
