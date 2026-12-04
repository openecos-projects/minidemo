// ECOS-compatible register layout; behavioral corrections are specified in README.
module ecos_timer #(parameter integer OPT=5, CW=32, PW=20)(
 input wire clk,resetn,psel,penable,pwrite,
 input wire [31:0] paddr,pwdata,input wire [3:0] pstrb,
 input wire exclk_i,cap_i,
 output reg [31:0] prdata,output wire pready,pslverr,irq_o
);
 wire rd=psel&&penable&&!pwrite,wr=psel&&penable&&pwrite;
 wire [3:0] addr=paddr[5:2];
 reg [7:0] ctrl;
 reg [PW-1:0] prescale,phase;
 reg [CW-1:0] compare,count,capture,timestamp,last_rise,period_value,high_value;
 reg irq_pending,cap_stopped,was_enabled,rise_seen;
 reg [1:0] capctrl,cap_pending;
 (* async_reg="true", keep=1 *) reg ext_meta,ext_sync,cap_meta,cap_sync;
 reg ext_prev,cap_prev;
 wire rising_ext=ext_sync&&!ext_prev;
 wire rising_cap=cap_sync&&!cap_prev,falling_cap=!cap_sync&&cap_prev;
 wire cap_event=(ctrl[6:4]==1 && rising_cap)||(ctrl[6:4]==2 && falling_cap);
 wire enabled=ctrl[2];
 wire tick=ctrl[1]?rising_ext:(phase==prescale);
 wire wrap=ctrl[3]?(count==0):(&count);
 wire timer_event=enabled&&was_enabled&&tick&&wrap&&ctrl[0];
 wire clear_irq=(rd&&addr==4)||(wr&&addr==6&&pwdata[0]);
 wire [1:0] cap_clear=(wr&&addr==10)?pwdata[1:0]:2'b0;
 wire measure=capctrl[0]&&rising_cap&&rise_seen;
 wire high_measure=capctrl[0]&&falling_cap&&rise_seen;
 assign pready=1;assign pslverr=0;
 assign irq_o=irq_pending||(capctrl[1]&&(|cap_pending));
 wire [CW-1:0] count_next,capture_next,time_next;
 wire [PW-1:0] phase_next;
 wire [CW-1:0] capture_delta;
 generate if(OPT<4)begin: delta_linear
   assign capture_delta=timestamp-last_rise;
 end else if(OPT>=7)begin: delta_lookahead
   localparam integer SEG=OPT==7?8:4;
   localparam integer PARTS=(CW+SEG-1)/SEG;
   wire [PARTS-1:0] gen_borrow,prop_borrow;
   for(genvar j=0;j<PARTS;j=j+1)begin: subtract
     localparam integer K=j*SEG,N=(K+SEG>CW)?CW-K:SEG;
     wire [j:0] terms;
     assign gen_borrow[j]=timestamp[K+:N]<last_rise[K+:N];
     assign prop_borrow[j]=timestamp[K+:N]==last_rise[K+:N];
     assign terms[j]=0;
     for(genvar h=0;h<j;h=h+1)begin: term
       if(h==j-1)begin: adjacent assign terms[h]=gen_borrow[h];end
       else begin: preceding assign terms[h]=gen_borrow[h]&&(&prop_borrow[j-1:h+1]);end
     end
     assign capture_delta[K+:N]=timestamp[K+:N]-last_rise[K+:N]-{{(N-1){1'b0}},(|terms)};
   end
 end else begin: delta_grouped
   localparam integer SEG=(OPT==4)?4:((OPT==5)?8:16);
   for(genvar k=0;k<CW;k=k+SEG)begin: subtract
     localparam integer N=(k+SEG>CW)?CW-k:SEG;
     wire borrow;
     if(k==0)begin: first assign borrow=0;end
     else begin: higher assign borrow=timestamp[k-1:0]<last_rise[k-1:0];end
     assign capture_delta[k+:N]=timestamp[k+:N]-last_rise[k+:N]-{{(N-1){1'b0}},borrow};
   end
 end endgenerate
 generate if(OPT==0)begin: arithmetic_reference
   assign count_next=ctrl[3]?count-1'b1:count+1'b1;
   assign capture_next=capture-1'b1;
   assign time_next=timestamp+1'b1;
   assign phase_next=phase+1'b1;
 end else begin: arithmetic_grouped
   localparam integer STEP=(OPT==1)?4:((OPT==2)?8:((OPT==3)?16:4));
   for(genvar k=0;k<CW;k=k+STEP)begin: chunks
     localparam integer N=(k+STEP>CW)?CW-k:STEP;
     wire carry_up,carry_down,cap_borrow,time_carry;
     if(k==0)begin: first
       assign carry_up=1;assign carry_down=1;assign cap_borrow=1;assign time_carry=1;
     end else begin: higher
       assign carry_up=&count[k-1:0];assign carry_down=~|count[k-1:0];
       assign cap_borrow=~|capture[k-1:0];assign time_carry=&timestamp[k-1:0];
     end
     assign count_next[k+:N]=ctrl[3]?count[k+:N]-{{(N-1){1'b0}},carry_down}:count[k+:N]+{{(N-1){1'b0}},carry_up};
     assign capture_next[k+:N]=capture[k+:N]-{{(N-1){1'b0}},cap_borrow};
     assign time_next[k+:N]=timestamp[k+:N]+{{(N-1){1'b0}},time_carry};
   end
   for(genvar k=0;k<PW;k=k+STEP)begin: prescaler
     localparam integer N=(k+STEP>PW)?PW-k:STEP;
     wire carry;
     if(k==0)begin: first assign carry=1;end else begin: higher assign carry=&phase[k-1:0];end
     assign phase_next[k+:N]=phase[k+:N]+{{(N-1){1'b0}},carry};
   end
 end endgenerate
 always @* begin
   prdata=0;
   if(rd)case(addr)
     0:prdata={24'b0,ctrl};1:prdata={{(32-PW){1'b0}},prescale};
     2:prdata={{(32-CW){1'b0}},capture};3:prdata={{(32-CW){1'b0}},compare};
     4,6:prdata={31'b0,irq_pending};5:prdata={{(32-CW){1'b0}},count};
     7:prdata={{(32-CW){1'b0}},period_value};8:prdata={{(32-CW){1'b0}},high_value};
     9:prdata={30'b0,capctrl};10:prdata={30'b0,cap_pending};
     default:prdata=0;
   endcase
 end
 always @(posedge clk or negedge resetn)begin
  if(!resetn)begin
   ctrl<=0;prescale<=0;phase<=0;compare<=0;count<=0;capture<=0;irq_pending<=0;
   cap_stopped<=0;was_enabled<=0;timestamp<=0;last_rise<=0;period_value<=0;high_value<=0;
   capctrl<=0;cap_pending<=0;rise_seen<=0;ext_meta<=0;ext_sync<=0;ext_prev<=0;cap_meta<=0;cap_sync<=0;cap_prev<=0;
  end else begin
   ext_meta<=exclk_i;ext_sync<=ext_meta;ext_prev<=ext_sync;
   cap_meta<=cap_i;cap_sync<=cap_meta;cap_prev<=cap_sync;
   was_enabled<=enabled;
   if(!enabled||!was_enabled||(wr&&addr==1)||phase==prescale)phase<=0;else phase<=phase_next;
   if(!enabled)count<=0;
   else if(!was_enabled)count<=compare;
   else if(tick)count<=wrap?compare:count_next;
   irq_pending<=(irq_pending&&!clear_irq)||timer_event;
   if(ctrl[6:4]==3)begin capture<=0;cap_stopped<=0;end
   else if(ctrl[6:4]==4)begin capture<={CW{1'b1}};cap_stopped<=0;end
   else if(ctrl[7]&&!cap_stopped)begin
     if(cap_event)cap_stopped<=1;
     else capture<=capture_next;
   end
   timestamp<=time_next;
   cap_pending<=(cap_pending&~cap_clear)|{high_measure,measure};
   if(!capctrl[0])rise_seen<=0;
   else begin
     if(rising_cap)begin
       if(rise_seen)period_value<=capture_delta;
       last_rise<=timestamp;rise_seen<=1;
     end
     if(high_measure)high_value<=capture_delta;
   end
   if(wr)case(addr)
     0:ctrl<=pwdata[7:0];1:prescale<=pwdata[PW-1:0];3:compare<=pwdata[CW-1:0];
     9:capctrl<=pwdata[1:0];default:begin end
   endcase
  end
 end
endmodule
