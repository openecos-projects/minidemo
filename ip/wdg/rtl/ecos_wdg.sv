// ECOS WDG register offsets; corrected event semantics are specified in README.
module ecos_wdg #(parameter integer OPT=2, CW=32, PW=20)(
 input wire clk,resetn,psel,penable,pwrite,
 input wire [31:0] paddr,pwdata,input wire [3:0] pstrb,input wire rtc_i,
 output reg [31:0] prdata,output wire pready,pslverr,reset_req
);
 wire access=psel&&penable;
 wire [3:0] addr=paddr[5:2];
 wire legal=paddr[1:0]==0 && addr<=6 && (!pwrite || (pstrb==4'hf && addr!=2 && addr!=4));
 wire wr=access&&pwrite&&legal,rd=access&&!pwrite&&legal;
 reg [2:0] ctrl;
 reg [PW-1:0] prescale,phase;
 reg [CW-1:0] compare,count,limit;
 reg unlocked,pending;
 (* async_reg="true",keep=1 *) reg rtc_meta,rtc_sync;
 reg rtc_prev;
 wire tick=ctrl[1]?(rtc_sync&&!rtc_prev):(phase==prescale);
 wire protected_write=wr&&unlocked;
 wire restart=protected_write&&(addr==0 || addr==1 || addr==3 || (addr==6&&pwdata[0]));
 wire terminal=(OPT==0)?(count==(compare-1'b1)):(count==limit);
 wire timeout_event=ctrl[2]&&ctrl[0]&&tick&&terminal&&!restart;
 wire [CW-1:0] count_next,new_limit;
 wire [PW-1:0] phase_next;
 generate if(OPT==0)begin: reference_arithmetic
  assign count_next=count+1'b1;assign phase_next=phase+1'b1;
  assign new_limit=pwdata[CW-1:0]-1'b1;
 end else begin: grouped_arithmetic
  localparam integer STEP=OPT==1?4:8;
  for(genvar k=0;k<CW;k=k+STEP)begin: count_parts
   localparam integer N=(k+STEP>CW)?CW-k:STEP;
   wire carry,borrow;
   if(k==0)begin: first assign carry=1;assign borrow=1;end
   else begin: higher assign carry=&count[k-1:0];assign borrow=~|pwdata[k-1:0];end
   assign count_next[k+:N]=count[k+:N]+{{(N-1){1'b0}},carry};
   assign new_limit[k+:N]=pwdata[k+:N]-{{(N-1){1'b0}},borrow};
  end
  for(genvar k=0;k<PW;k=k+STEP)begin: phase_parts
   localparam integer N=(k+STEP>PW)?PW-k:STEP;
   wire carry;
   if(k==0)begin: first assign carry=1;end else begin: higher assign carry=&phase[k-1:0];end
   assign phase_next[k+:N]=phase[k+:N]+{{(N-1){1'b0}},carry};
  end
 end endgenerate
 assign pready=1;assign pslverr=access&&!legal;assign reset_req=pending;
 always @* begin
  prdata=0;
  if(rd)case(addr)
   0:prdata={29'b0,ctrl};1:prdata={{(32-PW){1'b0}},prescale};
   2:prdata={{(32-CW){1'b0}},count};3:prdata={{(32-CW){1'b0}},compare};
   4:prdata={31'b0,pending};5:prdata=unlocked?32'h5f3759df:0;
   default:prdata=0;
  endcase
 end
 always @(posedge clk or negedge resetn)begin
  if(!resetn)begin
   ctrl<=0;prescale<=0;phase<=0;compare<=0;count<=0;limit<={CW{1'b1}};
   unlocked<=0;pending<=0;rtc_meta<=0;rtc_sync<=0;rtc_prev<=0;
  end else begin
   rtc_meta<=rtc_i;rtc_sync<=rtc_meta;rtc_prev<=rtc_sync;
   if(!ctrl[2]||restart)begin phase<=0;count<=0;end
   else begin
    if(phase==prescale)phase<=0;else phase<=phase_next;
    if(tick)count<=terminal?{CW{1'b0}}:count_next;
   end
   // A new timeout wins over status read-clear. Feed/config restart wins over a tick.
   pending<=(pending&&!(rd&&addr==4))||timeout_event;
   if(wr)unlocked<=(addr==5&&pwdata==32'h5f3759df);
   if(protected_write)case(addr)
    0:ctrl<=pwdata[2:0];1:prescale<=pwdata[PW-1:0];
    3:begin compare<=pwdata[CW-1:0];limit<=new_limit;end
    default:begin end
   endcase
  end
 end
endmodule
