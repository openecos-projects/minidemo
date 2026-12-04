// Four edge-aligned PWM channels. ECOS register polarity retained: count >= CR.
module ecos_pwm #(parameter integer OPT=9,W=16)(
 input wire clk,resetn,psel,penable,pwrite,
 input wire [31:0] paddr,pwdata,input wire [3:0] pstrb,
 output reg [31:0] prdata,output wire pready,pslverr,irq_o,output reg [3:0] pwm_o
);
 reg [2:0] ctrl;
 reg [W-1:0] prescale,phase,period,count,cr0,cr1,cr2,cr3;
 reg pending;
 wire rd=psel&&penable&&!pwrite,wr=psel&&penable&&pwrite;
 wire [3:0] addr=paddr[5:2];
 wire enabled=ctrl[1]&&!ctrl[2];
 wire tick=phase==prescale;
 wire [W-1:0] count_plus,phase_plus;
 wire [W-1:0] period_limit,write_limit;
 generate if(OPT>=9)begin: decrement_chunks
  localparam integer STEP=(OPT==9)?1:((OPT==10)?4:8);
  for(genvar k=0;k<W;k=k+STEP)begin: part
   localparam integer N=k+STEP>W?W-k:STEP;
   wire borrow;
   if(k==0)begin: first assign borrow=1;end
   else begin: higher assign borrow=~|pwdata[k-1:0];end
   assign write_limit[k+:N]=pwdata[k+:N]-{{(N-1){1'b0}},borrow};
  end
 end else begin: direct_decrement
  assign write_limit=pwdata[W-1:0]-1'b1;
 end endgenerate
 generate if(OPT==4||OPT==6||OPT>=7)begin: encoded_period
  reg [W-1:0] limit_q;
  always @(posedge clk or negedge resetn)
   if(!resetn)limit_q<={W{1'b1}};
   else if(wr&&addr==3)limit_q<=write_limit;
  assign period_limit=limit_q;
 end else begin: direct_period
  assign period_limit=period-1'b1;
 end endgenerate
 wire terminal=count>=period_limit;
 wire event_bit=enabled&&tick&&terminal&&ctrl[0];
 wire clear_bit=(rd&&addr==8)||(wr&&addr==9&&pwdata[0]);
 wire [W-1:0] next_count=ctrl[2]?{W{1'b0}}:(!ctrl[1]?count:(tick?(terminal?{W{1'b0}}:count_plus):count));
 wire [2:0] next_ctrl=(wr&&addr==0)?pwdata[2:0]:ctrl;
 wire [W-1:0] next_cr0=(wr&&addr==4)?pwdata[W-1:0]:cr0;
 wire [W-1:0] next_cr1=(wr&&addr==5)?pwdata[W-1:0]:cr1;
 wire [W-1:0] next_cr2=(wr&&addr==6)?pwdata[W-1:0]:cr2;
 wire [W-1:0] next_cr3=(wr&&addr==7)?pwdata[W-1:0]:cr3;
 assign pready=1;assign pslverr=0;assign irq_o=pending;
 generate if(OPT==0)begin: linear
  assign count_plus=count+1'b1;assign phase_plus=phase+1'b1;
 end else begin: chunks
  localparam integer STEP=(OPT==1)?4:((OPT==2)?8:2);
  for(genvar k=0;k<W;k=k+STEP)begin: part
   localparam integer N=k+STEP>W?W-k:STEP;
   wire cc,pc;
   if(k==0)begin: first assign cc=1;assign pc=1;end
   else begin: higher assign cc=&count[k-1:0];assign pc=&phase[k-1:0];end
   assign count_plus[k+:N]=count[k+:N]+{{(N-1){1'b0}},cc};
   assign phase_plus[k+:N]=phase[k+:N]+{{(N-1){1'b0}},pc};
  end
 end endgenerate
 reg [31:0] bank0,bank1;
 always @* begin
  bank0=0;bank1=0;
  case(addr[1:0])
   0:begin bank0={29'b0,ctrl};bank1={{(32-W){1'b0}},cr0};end
   1:begin bank0={{(32-W){1'b0}},prescale};bank1={{(32-W){1'b0}},cr1};end
   2:begin bank0={{(32-W){1'b0}},count};bank1={{(32-W){1'b0}},cr2};end
   3:begin bank0={{(32-W){1'b0}},period};bank1={{(32-W){1'b0}},cr3};end
  endcase
  prdata=0;
  if(OPT>=8)begin
   if(rd)case(addr[3:2])
    0:prdata=bank0;1:prdata=bank1;
    2:if(!addr[1])prdata={31'b0,pending};default:prdata=0;
   endcase
  end else if(OPT>=7)begin
   prdata=({32{rd&&addr==0}}&{29'b0,ctrl}) |
    ({32{rd&&addr==1}}&{{(32-W){1'b0}},prescale}) |
    ({32{rd&&addr==2}}&{{(32-W){1'b0}},count}) |
    ({32{rd&&addr==3}}&{{(32-W){1'b0}},period}) |
    ({32{rd&&addr==4}}&{{(32-W){1'b0}},cr0}) |
    ({32{rd&&addr==5}}&{{(32-W){1'b0}},cr1}) |
    ({32{rd&&addr==6}}&{{(32-W){1'b0}},cr2}) |
    ({32{rd&&addr==7}}&{{(32-W){1'b0}},cr3}) |
    ({32{rd&&(addr==8||addr==9)}}&{31'b0,pending});
  end else if(rd)case(addr)
   0:prdata={29'b0,ctrl};1:prdata={{(32-W){1'b0}},prescale};2:prdata={{(32-W){1'b0}},count};
   3:prdata={{(32-W){1'b0}},period};4:prdata={{(32-W){1'b0}},cr0};5:prdata={{(32-W){1'b0}},cr1};
   6:prdata={{(32-W){1'b0}},cr2};7:prdata={{(32-W){1'b0}},cr3};8,9:prdata={31'b0,pending};default:prdata=0;
  endcase
 end
 always @(posedge clk or negedge resetn)begin
  if(!resetn)begin ctrl<=0;prescale<=0;phase<=0;period<=0;count<=0;cr0<=0;cr1<=0;cr2<=0;cr3<=0;pending<=0;pwm_o<=0;end
  else begin
   if(!enabled||tick||(wr&&addr==1))phase<=0;else phase<=phase_plus;
   count<=next_count;
   pending<=(pending&&!clear_bit)||event_bit;
   // Output registers avoid multi-bit counter decode glitches at package pins.
   if(!next_ctrl[1]||next_ctrl[2])pwm_o<=0;
   else if(OPT==5||OPT==6)begin
    if(ctrl[2]||(enabled&&tick&&terminal))pwm_o<={next_cr3==0,next_cr2==0,next_cr1==0,next_cr0==0};
    else if(enabled&&tick)pwm_o<={count_plus>=next_cr3,count_plus>=next_cr2,count_plus>=next_cr1,count_plus>=next_cr0};
    else pwm_o<={count>=next_cr3,count>=next_cr2,count>=next_cr1,count>=next_cr0};
   end else pwm_o<={next_count>=next_cr3,next_count>=next_cr2,next_count>=next_cr1,next_count>=next_cr0};
   if(wr)case(addr)
    0:ctrl<=pwdata[2:0];1:prescale<=pwdata[W-1:0];3:period<=pwdata[W-1:0];
    4:cr0<=pwdata[W-1:0];5:cr1<=pwdata[W-1:0];6:cr2<=pwdata[W-1:0];7:cr3<=pwdata[W-1:0];default:begin end
   endcase
  end
 end
endmodule
