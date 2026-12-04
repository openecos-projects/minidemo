`timescale 1ns/1ps
module gpio_pad_tb;
 reg oe,data,ext;
 tri vendor_pad,adapter_pad;
 wire vendor_c,adapter_c;
 supply1 vdd,vddio;supply0 vss,vssio;
 assign vendor_pad=ext;assign adapter_pad=ext;
 P65_1233_PBMUX vendor(.C(vendor_c),.A(),.PAD(vendor_pad),.IE(1'b1),.CS(1'b1),.I(data),.OE(oe),.OD(1'b0),.PU(1'b0),.PD(1'b0),.DS0(1'b0),.DS1(1'b1),.VDD(vdd),.VDDIO(vddio),.VSS(vss),.VSSIO(vssio));
 ecos_gpio_pad adapter(.sense(adapter_c),.pad(adapter_pad),.data(data),.enable(oe));
 function automatic four(input integer i);
  case(i)0:four=0;1:four=1;2:four=1'bx;3:four=1'bz;endcase
 endfunction
 integer n=0;
 initial begin
  for(integer mode=0;mode<2;mode++)for(integer val=0;val<4;val++)for(integer driver=0;driver<4;driver++)begin
   oe=mode;data=four(val);ext=four(driver);#1;
   if(vendor_pad!==adapter_pad || vendor_c!==adapter_c)$fatal(1,"GPIO pad mismatch");
   n++;
  end
  $display("GPIO_PAD_EQUIVALENCE_PASS %0d",n);$finish;
 end
endmodule
