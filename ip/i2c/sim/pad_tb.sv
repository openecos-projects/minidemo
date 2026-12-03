`timescale 1ns/1ps
module i2c_pad_tb;
    reg oe, ie, cs, data, ext,od;
    tri vendor_pad, adapter_pad, vendor_a, adapter_a;
    wire vendor_c, adapter_c;
    supply1 vdd, vddio;
    supply0 vss, vssio;
    assign vendor_pad = ext;
    assign adapter_pad = ext;
    P65_1233_PBMUX vendor (
        .C(vendor_c),.A(vendor_a),.PAD(vendor_pad),.IE(ie),.CS(cs),.I(data),
        .OE(oe),.OD(od),.PU(1'b0),.PD(1'b0),.DS0(1'b0),.DS1(1'b1),
        .VDD(vdd),.VDDIO(vddio),.VSS(vss),.VSSIO(vssio));
    P65_1233_PBMUX_functional adapter (
        .C(adapter_c),.A(adapter_a),.PAD(adapter_pad),.IE(ie),.CS(cs),.I(data),
        .OE(oe),.OD(od),.PU(1'b0),.PD(1'b0),.DS0(1'b0),.DS1(1'b1));
    function automatic four(input integer i);
        case (i) 0:four=0; 1:four=1; 2:four=1'bx; 3:four=1'bz; endcase
    endfunction
    integer n=0;
    initial begin
        for(integer mode=0;mode<2;mode=mode+1)
        for(integer drain=0;drain<2;drain=drain+1)
        for(integer receiver=0;receiver<2;receiver=receiver+1)
        for(integer schmitt=0;schmitt<2;schmitt=schmitt+1)
        for(integer value=0;value<4;value=value+1)
        for(integer driver=0;driver<4;driver=driver+1) begin
            oe=mode; ie=receiver;od=drain; cs=!schmitt; data=four(value); ext=four(driver);
            #1;
            if (vendor_pad !== adapter_pad || vendor_c !== adapter_c)
                $fatal(1,"pad mismatch mode=%d data=%b external=%b CS=%b vendor=%b/%b adapter=%b/%b",
                       mode,data,ext,cs,vendor_pad,vendor_c,adapter_pad,adapter_c);
            n=n+1;
        end
        $display("I2C_PAD_EQUIVALENCE_PASS %0d four-state cases",n);
        $finish;
    end
endmodule
