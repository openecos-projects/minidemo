// Cold reset clears cause; warm resets retain it and hold the system in reset.
module ecos_reset_ctrl #(parameter integer HOLD_CYCLES=16)(
 input wire clk,cold_reset,wdg_req,sw_req,input wire [2:0] clear_cause,
 output wire sys_reset,output reg [2:0] cause
);
 localparam integer W=$clog2(HOLD_CYCLES+1);
 reg [W-1:0] remaining;
 assign sys_reset=cold_reset || (remaining!=0);
 always @(posedge clk or posedge cold_reset)begin
  if(cold_reset)begin remaining<=W'(HOLD_CYCLES);cause<=3'b001;end
  else begin
   if(wdg_req||sw_req)remaining<=W'(HOLD_CYCLES);
   else if(remaining!=0)remaining<=remaining-1'b1;
   cause<=(cause&~clear_cause)|{sw_req,wdg_req,1'b0};
  end
 end
endmodule
