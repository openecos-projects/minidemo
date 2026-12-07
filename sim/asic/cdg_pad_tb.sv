`timescale 1ns/1ps
module cdg_pad_tb;
    reg oe, ie, st, data, ext, release_line;
    tri vendor_pad, adapter_pad, old_pad;
    tri1 vendor_od, old_od;
    wire vendor_c, adapter_c, old_c, vendor_od_c, old_od_c;
    supply1 vdd, vddio;
    supply0 vss, vssio;
    assign vendor_pad = ext;
    assign adapter_pad = ext;
    assign old_pad = ext;
    // An external open-drain device can stretch/arbitrate while our line is released.
    assign vendor_od = ext;
    assign old_od = ext;
    PDBSDU vendor(.PAD(vendor_pad),.OE(oe),.PU(1'b0),.PD(1'b0),.A(data),
        .S0(1'b1),.S1(1'b1),.S2(1'b0),.C(vendor_c),.IE(ie),.ST(st));
    PDBSDU_adapter adapter(.PAD(adapter_pad),.OE(oe),.PU(1'b0),.PD(1'b0),.A(data),
        .S0(1'b1),.S1(1'b1),.S2(1'b0),.C(adapter_c),.IE(ie),.ST(st));
    P65_1233_PBMUX old_io(.C(old_c),.A(),.PAD(old_pad),.IE(ie),.CS(~st),.I(data),
        .OE(oe),.OD(1'b0),.PU(1'b0),.PD(1'b0),.DS0(1'b0),.DS1(1'b1),
        .VDD(vdd),.VDDIO(vddio),.VSS(vss),.VSSIO(vssio));
`ifdef CDG_WITH_I2C
    ecos_i2c_pad new_open_drain(.pad(vendor_od),.release_line(release_line),.sense(vendor_od_c));
`else
    PDBSDU new_open_drain(.PAD(vendor_od),.OE(~release_line),.PU(1'b0),.PD(1'b0),.A(1'b0),
        .S0(1'b1),.S1(1'b1),.S2(1'b0),.C(vendor_od_c),.IE(1'b1),.ST(1'b1));
`endif
    P65_1233_PBMUX old_open_drain(.C(old_od_c),.A(),.PAD(old_od),.IE(1'b1),.CS(1'b0),.I(release_line),
        .OE(1'b1),.OD(1'b1),.PU(1'b0),.PD(1'b0),.DS0(1'b0),.DS1(1'b1),
        .VDD(vdd),.VDDIO(vddio),.VSS(vss),.VSSIO(vssio));
    function automatic four(input integer i);
        case(i) 0:four=0; 1:four=1; 2:four=1'bx; 3:four=1'bz; endcase
    endfunction
`ifdef CDG_WITH_GPIO
    tri gpio_pad, gpio_reference;
    wire gpio_sense, gpio_reference_sense;
    assign gpio_pad=ext;
    assign gpio_reference=ext;
    ecos_gpio_pad gpio_dut(.pad(gpio_pad),.data(data),.enable(oe),.sense(gpio_sense));
    P65_1233_PBMUX gpio_old(.C(gpio_reference_sense),.A(),.PAD(gpio_reference),.IE(1'b1),.CS(1'b1),.I(data),
        .OE(oe),.OD(1'b0),.PU(1'b0),.PD(1'b0),.DS0(1'b0),.DS1(1'b1),
        .VDD(vdd),.VDDIO(vddio),.VSS(vss),.VSSIO(vssio));
`endif
    integer cases=0;
    initial begin
        release_line=1;
        for(integer schmitt=0;schmitt<2;schmitt++)
        for(integer output_en=0;output_en<4;output_en++)
        for(integer input_en=0;input_en<4;input_en++)
        for(integer value=0;value<4;value++)
        for(integer external_value=0;external_value<4;external_value++) begin
            st=schmitt[0]; oe=four(output_en); ie=four(input_en);
            data=four(value); ext=four(external_value); #1;
            if (vendor_pad !== adapter_pad || vendor_c !== adapter_c)
                $fatal(1,"CDG adapter mismatch OE=%b IE=%b A=%b ext=%b",oe,ie,data,ext);
            if (vendor_pad !== old_pad || vendor_c !== old_c)
                $fatal(1,"IO migration mismatch OE=%b IE=%b A=%b ext=%b new=%b/%b old=%b/%b",
                       oe,ie,data,ext,vendor_pad,vendor_c,old_pad,old_c);
`ifdef CDG_WITH_GPIO
            if (gpio_pad !== gpio_reference || gpio_sense !== gpio_reference_sense)
                $fatal(1,"GPIO migration mismatch OE=%b data=%b ext=%b",oe,data,ext);
`endif
            cases++;
        end
        for(integer release_value=0;release_value<4;release_value++)
        for(integer external_value=0;external_value<4;external_value++) begin
            release_line=four(release_value);ext=four(external_value);#1;
            if (vendor_od !== old_od || vendor_od_c !== old_od_c)
                $fatal(1,"open-drain migration mismatch release=%b external=%b",release_line,ext);
`ifdef CDG_WITH_GPIO
            if (gpio_pad !== gpio_reference || gpio_sense !== gpio_reference_sense)
                $fatal(1,"GPIO migration mismatch OE=%b data=%b ext=%b",oe,data,ext);
`endif
            cases++;
        end
        $display("CDG_PAD_PASS cases=%0d",cases);
        $finish;
    end
endmodule
