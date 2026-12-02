module timer_formal #(parameter CHUNK=8)(input clk);
    (* anyseq *) reg reset,write_low,write_high;
    (* anyseq *) reg [31:0] write_data;
    wire [63:0] value;
    rv32_mtime #(.CHUNK(CHUNK)) dut(.*);
    reg initialized=0;
    reg [63:0] reference;
    always @(posedge clk)begin
        initialized<=1;
        if(!initialized)assume(reset);
        if(reset)reference<=0;
        else begin
            reference<=reference+64'd1;
            if(write_low)reference[31:0]<=write_data;
            if(write_high)reference[63:32]<=write_data;
        end
        if(initialized)begin
            assert(value==reference);
            cover(value==0 && $past(value)==64'hffffffffffffffff && !$past(reset));
            cover(write_low && value[31:0]==32'hffffffff && !reset);
            cover(write_high && value[31:0]==32'hffffffff && !reset);
            cover(write_low && write_high && !reset);
            cover(reset && value!=0);
        end
    end
endmodule
