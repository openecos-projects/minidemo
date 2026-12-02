// This property does not assert the exact short-dividend latency. It proves
// that every accepted divide completes within 22 edges (acceptance included),
// and that divide-by-zero completes on the acceptance edge with the ISA result.
module div_deadline(input clk);
    (* anyseq *) reg reset,start,consume,is_signed,want_remainder;
    (* anyseq *) reg [31:0] a,b;
    wire ready;
    wire [31:0] result;
    rv32_srt4 dut(.*);
    reg initialized=0,busy;
    reg [4:0] remaining;
    reg zero;
    reg [31:0] zero_result;
    reg completed;
    reg aborted;
    always @(posedge clk)begin
        initialized<=1;
        if(!initialized)assume(reset);
        if(initialized)begin
            assert(!ready || busy);
            if(busy && remaining==0)assert(ready);
            if(busy && zero)begin assert(ready);assert(result==zero_result);end
            if($past(reset))assert(!ready);
            if($past(ready && !consume && !reset))begin
                assert(ready);assert(result==$past(result));
            end
            cover(ready && !zero);
            cover(ready && zero);
            cover(completed && ready);
            cover(aborted && ready);
        end
        if(reset)begin busy<=0;remaining<=0;zero<=0;completed<=0;aborted<=0;end
        else if(!busy)begin
            if(start)begin
                busy<=1;remaining<=b==0 ? 0 : 21;
                zero<=b==0;zero_result<=want_remainder ? a : 32'hffffffff;
            end
        end else if(ready && consume)begin busy<=0;completed<=1;end
        else if(remaining!=0)remaining<=remaining-1'b1;
        if(initialized && reset && busy && !ready)aborted<=1;
    end
endmodule
