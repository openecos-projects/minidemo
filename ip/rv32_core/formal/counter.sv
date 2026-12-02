module counter_formal #(parameter CHUNK=8)(input clk);
    (* anyseq *) reg reset,increment,write_enable,write_high;
    (* anyseq *) reg [31:0] write_data;
    wire [63:0] value;
    rv32_counter64 #(.CHUNK(CHUNK)) dut(.*);
    reg initialized=0;
    reg [63:0] reference;
    always @(posedge clk)begin
        initialized<=1;
        if(!initialized)assume(reset);
        if(reset)reference<=0;
        else if(write_enable)begin
            if(write_high)reference[63:32]<=write_data;
            else reference[31:0]<=write_data;
        end else if(increment)reference<=reference+64'd1;
        if(initialized)begin
            assert(value==reference);
            cover(value==0 && $past(value)==64'hffffffffffffffff && !$past(reset));
            cover(increment && write_enable && !write_high && value[31:0]==32'hffffffff && !reset);
            cover(increment && write_enable && write_high && value[31:0]==32'hffffffff && !reset);
            cover(!increment && !write_enable && value!=0 && !reset);
            cover(reset && value!=0);
        end
    end
endmodule
