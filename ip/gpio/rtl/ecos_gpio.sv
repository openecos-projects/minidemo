// ECOS GPIO/PINMUX. Vendor source and licenses are preserved in ../vendor.
// OPT selects equivalent logic organizations; no extra bus or pin latency.
module ecos_gpio #(
 parameter integer WIDTH=32, OPT=4,
 parameter [WIDTH-1:0] IOFCFG_RESET_VAL={WIDTH{1'b1}}
)(
 input wire clk,resetn,psel,penable,pwrite,
 input wire [31:0] paddr,pwdata,input wire [3:0] pstrb,
 input wire [WIDTH-1:0] gpio_i,alt0_o,alt0_oe,alt1_o,alt1_oe,
 output wire [WIDTH-1:0] gpio_o,gpio_oe,alt_i,
 output wire pready,pslverr,irq_o,output reg [31:0] prdata
);
 reg [WIDTH-1:0] direction,data_out,int_enable,type0,type1,pending,iofcfg,pinmux;
 (* async_reg="true", keep=1 *) reg [WIDTH-1:0] sync_meta,sync_data;
 reg [WIDTH-1:0] sampled;
 wire access=psel && penable;
 wire [3:0] address=paddr[5:2];
 // Preserve the original local APB word decoding and ignored PSTRB behavior.
 // SoC wrapper rejects non-word accesses before they reach this interface.
 wire wr=access && pwrite,rd=access && !pwrite;
 wire [WIDTH-1:0] event_bits,clear_bits;
 assign pready=1'b1;assign pslverr=1'b0;assign irq_o=|pending;
 assign clear_bits=(rd && address==6) ? {WIDTH{1'b1}} :
                   (wr && address==9) ? pwdata[WIDTH-1:0] : {WIDTH{1'b0}};
 assign alt_i=gpio_i & iofcfg;
 generate if(OPT==0)begin: reference
   for(genvar k=0;k<WIDTH;k=k+1)begin: pin
     reg trigger;
     always @* case({type1[k],type0[k]})
       2'b00:trigger=sampled[k];
       2'b01:trigger=!sampled[k];
       2'b10:trigger=sync_data[k] && !sampled[k];
       2'b11:trigger=!sync_data[k] && sampled[k];
     endcase
     assign event_bits[k]=int_enable[k] && trigger;
   end
 end else begin: factored
   assign event_bits=int_enable & (({WIDTH{1'b1}}^type1) & (sampled^type0) |
                         type1 & (sync_data^sampled) & (sync_data^type0));
 end endgenerate
 // Per-bit routing: GPIO or one of two alternate functions, including direction.
 generate if(OPT==0)begin: nested_mux
   for(genvar k=0;k<WIDTH;k=k+1)begin: pin
     assign gpio_o[k]=iofcfg[k] ? (pinmux[k] ? alt1_o[k] : alt0_o[k]) : data_out[k];
     assign gpio_oe[k]=iofcfg[k] ? (pinmux[k] ? alt1_oe[k] : alt0_oe[k]) : direction[k];
   end
 end else begin: onehot_mux
   wire [WIDTH-1:0] select0=iofcfg & ~pinmux,select1=iofcfg & pinmux;
   assign gpio_o=(data_out & ~iofcfg) | (alt0_o & select0) | (alt1_o & select1);
   assign gpio_oe=(direction & ~iofcfg) | (alt0_oe & select0) | (alt1_oe & select1);
 end endgenerate
 generate if(OPT<2)begin: flat_read
 always @* begin
   prdata=0;
   if(rd)case(address)
     0:prdata={{(32-WIDTH){1'b0}},direction};
     1:prdata={{(32-WIDTH){1'b0}},sampled};
     2:prdata={{(32-WIDTH){1'b0}},data_out};
     3:prdata={{(32-WIDTH){1'b0}},int_enable};
     4:prdata={{(32-WIDTH){1'b0}},type0};
     5:prdata={{(32-WIDTH){1'b0}},type1};
     6,9:prdata={{(32-WIDTH){1'b0}},pending};
     7:prdata={{(32-WIDTH){1'b0}},iofcfg};
     8:prdata={{(32-WIDTH){1'b0}},pinmux};
     default:prdata=0;
   endcase
 end
 end else if(OPT==2)begin: banked_read
   reg [WIDTH-1:0] bank0,bank1,bank2;
   always @* begin
     bank0=0;bank1=0;bank2=0;
     case(address[1:0])
       0:begin bank0=direction;bank1=type0;bank2=pinmux;end
       1:begin bank0=sampled;bank1=type1;bank2=pending;end
       2:begin bank0=data_out;bank1=pending;end
       3:begin bank0=int_enable;bank1=iofcfg;end
     endcase
     prdata=0;
     if(rd)case(address[3:2])
       0:prdata={{(32-WIDTH){1'b0}},bank0};
       1:prdata={{(32-WIDTH){1'b0}},bank1};
       2:prdata={{(32-WIDTH){1'b0}},bank2};
       default:prdata=0;
     endcase
   end
 end else if(OPT==4)begin: column_read
   reg [WIDTH-1:0] c0,c1,c2,c3;
   always @* begin
     c0=0;c1=0;c2=0;c3=0;
     case(address[3:2])
       0:begin c0=direction;c1=sampled;c2=data_out;c3=int_enable;end
       1:begin c0=type0;c1=type1;c2=pending;c3=iofcfg;end
       2:begin c0=pinmux;c1=pending;end
       default:begin end
     endcase
     prdata=0;
     if(rd)case(address[1:0])
       0:prdata={{(32-WIDTH){1'b0}},c0};
       1:prdata={{(32-WIDTH){1'b0}},c1};
       2:prdata={{(32-WIDTH){1'b0}},c2};
       3:prdata={{(32-WIDTH){1'b0}},c3};
     endcase
   end
 end else begin: masked_read
   wire [WIDTH-1:0] words[0:9];
   assign words[0]=direction;assign words[1]=sampled;assign words[2]=data_out;
   assign words[3]=int_enable;assign words[4]=type0;assign words[5]=type1;
   assign words[6]=pending;assign words[7]=iofcfg;assign words[8]=pinmux;assign words[9]=pending;
   reg [WIDTH-1:0] result;
   always @* begin
     result=0;
     for(integer i=0;i<10;i=i+1)result=result | (words[i] & {WIDTH{rd && address==4'(i)}});
     prdata={{(32-WIDTH){1'b0}},result};
   end
 end endgenerate
 always @(posedge clk or negedge resetn)begin
   if(!resetn)begin
     direction<=0;data_out<=0;int_enable<=0;type0<=0;type1<=0;pending<=0;
     iofcfg<=IOFCFG_RESET_VAL;pinmux<=0;sync_meta<=0;sync_data<=0;sampled<=0;
   end else begin
     sync_meta<=gpio_i;sync_data<=sync_meta;sampled<=sync_data;
     // Every pin captures independently. A new event wins over a simultaneous clear.
     pending<=(pending & ~clear_bits) | event_bits;
     if(wr)case(address)
       0:direction<=pwdata[WIDTH-1:0];
       2:data_out<=pwdata[WIDTH-1:0];
       3:int_enable<=pwdata[WIDTH-1:0];
       4:type0<=pwdata[WIDTH-1:0];
       5:type1<=pwdata[WIDTH-1:0];
       7:iofcfg<=pwdata[WIDTH-1:0];
       8:pinmux<=pwdata[WIDTH-1:0];
       10:data_out<=data_out | pwdata[WIDTH-1:0];
       11:data_out<=data_out & ~pwdata[WIDTH-1:0];
       12:data_out<=data_out ^ pwdata[WIDTH-1:0];
       default:begin end
     endcase
   end
 end
endmodule
