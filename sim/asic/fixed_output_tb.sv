`timescale 1ns/1ps
module fixed_output_tb;
    reg data, ext;
    tri fixed_pad, generic_pad, n55_pad;
    wire generic_sense;
    supply1 vdd, vddio;
    supply0 vss, vssio;
    assign fixed_pad=ext;
    assign generic_pad=ext;
    assign n55_pad=ext;
    tc_io_out_pad dut(.pad(fixed_pad),.c2p(data));
    tc_io_tri_pad previous(.pad(generic_pad),.c2p(data),.c2p_en(1'b1),.p2c(generic_sense));
    P65_1233_PBMUX n55(.C(),.A(),.PAD(n55_pad),.IE(1'b0),.CS(1'b1),.I(data),
        .OE(1'b1),.OD(1'b0),.PU(1'b0),.PD(1'b0),.DS0(1'b0),.DS1(1'b1),
        .VDD(vdd),.VDDIO(vddio),.VSS(vss),.VSSIO(vssio));
    function automatic four(input integer i);
        case(i) 0:four=0;1:four=1;2:four=1'bx;3:four=1'bz;endcase
    endfunction
    integer checks=0;
    task automatic check_state(input integer state);
        data=four(state/4);ext=four(state%4);#1;
        if(fixed_pad !== generic_pad || fixed_pad !== n55_pad)
            $fatal(1,"fixed output mismatch data=%b ext=%b fixed=%b generic=%b n55=%b",data,ext,fixed_pad,generic_pad,n55_pad);
        if(generic_sense !== 1'b0)
            $fatal(1,"reference disabled receiver is not zero");
        if(dut.u_PDBSDU.OE !== 1'b1 || dut.u_PDBSDU.IE !== 1'b0 ||
           dut.u_PDBSDU.PU !== 1'b0 || dut.u_PDBSDU.PD !== 1'b0 ||
           dut.u_PDBSDU.ST !== 1'b0 || {dut.u_PDBSDU.S2,dut.u_PDBSDU.S1,dut.u_PDBSDU.S0} !== 3'b011)
            $fatal(1,"fixed output electrical mode changed");
        checks++;
    endtask
    initial begin
        for(integer from=0;from<16;from++)
        for(integer to=0;to<16;to++)begin
            check_state(from);check_state(to);
        end
        $display("FIXED_OUTPUT_PASS checks=%0d",checks);
        $finish;
    end
endmodule
