// N55 push-pull GPIO: receiver stays on for external sensing and readback.
module ecos_gpio_pad(input wire data,enable,output wire sense,inout wire pad);
    wire analog_unused;
    (* keep, dont_touch="true" *) P65_1233_PBMUX u_pad (
        .C(sense),.A(analog_unused),.PAD(pad),.IE(1'b1),.CS(1'b1),.I(data),.OE(enable),.OD(1'b0),
        .PU(1'b0),.PD(1'b0),.DS0(1'b0),.DS1(1'b1)
    );
endmodule
