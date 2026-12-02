// Transaction control proof on the actual arithmetic RTL. No result arithmetic
// is substituted. Inputs, reset, start while busy and output backpressure are
// unrestricted after the initial reset.
module muldiv_protocol #(parameter DIVIDER=0)(input clk);
    (* anyseq *) reg reset,start,consume;
    (* anyseq *) reg [31:0] a,b;
    (* anyseq *) reg signed_a,signed_b,want_remainder;
    wire ready;
    wire [63:0] result;
    generate if(DIVIDER)begin: division
        rv32_srt4 dut(.clk(clk),.reset(reset),.start(start),.consume(consume),
            .a(a),.b(b),.is_signed(signed_a),.want_remainder(want_remainder),
            .ready(ready),.result(result[31:0]));
        assign result[63:32]=0;
    end else begin: multiplication
        rv32_booth_wallace dut(.clk(clk),.reset(reset),.start(start),.consume(consume),
            .a(a),.b(b),.signed_a(signed_a),.signed_b(signed_b),.ready(ready),.result(result));
    end endgenerate
    wire [31:0] abs_a=signed_a && a[31] ? -a : a;
    wire [31:0] abs_b=signed_a && b[31] ? -b : b;
    reg initialized=0;
    reg busy;
    reg [4:0] remaining;
    reg [1:0] completed;
    reg aborted;
    reg divide_zero;
    reg [31:0] zero_result;
    always @(posedge clk)begin
        initialized<=1;
        if(!initialized)assume(reset);
        if(initialized)begin
            assert(ready==(busy && remaining==0));
            if($past(reset))assert(!ready);
            if($past(ready && !consume && !reset))begin
                assert(ready);
                assert(result==$past(result));
            end
            if(DIVIDER && ready && divide_zero)assert(result[31:0]==zero_result);
            cover(ready && remaining==0);
            cover(completed==2);
            cover(aborted && ready);
            if(DIVIDER)cover(ready && !divide_zero);
        end
        if(reset)begin busy<=0;remaining<=0;completed<=0;aborted<=0;divide_zero<=0;end
        else if(!busy)begin
            if(start)begin
                busy<=1;
                remaining<=DIVIDER ? b==0 ? 0 : abs_a<abs_b ? 3 : 21 : 3;
                divide_zero<=DIVIDER && b==0;
                zero_result<=want_remainder ? a : 32'hffffffff;
            end
        end else if(remaining!=0)remaining<=remaining-1'b1;
        else if(consume)begin busy<=0;if(completed!=2)completed<=completed+1'b1;end
        // Record a real reset abort, retaining the observation across reset.
        if(initialized && reset && busy && remaining!=0)aborted<=1;
    end
    // These are assertions, not assumptions. The observation wires are bound
    // to the existing DUT nets by protocol.py; audit.py checks the connection.
    generate if(DIVIDER)begin: invariants
    (* keep *) wire [3:0] observe_state,observe_iteration;
    (* keep *) wire [31:0] observe_abs_a,observe_abs_b,observe_magnitude_a,observe_magnitude_b;
    reg short_path;
    reg [31:0] expected_abs_a,expected_abs_b;
    always @(posedge clk) begin
        if (!reset && !busy && start) begin
            short_path<=abs_a<abs_b;
            expected_abs_a<=abs_a;expected_abs_b<=abs_b;
        end
        if (initialized) begin
            if(busy && divide_zero) assert(remaining==0);
            if (!busy) assert(observe_state==0);
            else if(remaining==0) assert(observe_state==7);
            else if(short_path) begin
                case(remaining)
                  3:assert(observe_state==1);
                  2:assert(observe_state==2);
                  1:assert(observe_state==6);
                  default:assert(0);
                endcase
            end else begin
                case(remaining)
                  21:assert(observe_state==1);
                  20:assert(observe_state==2);
                  19:assert(observe_state==3);
                  2:assert(observe_state==5);
                  1:assert(observe_state==6);
                  default:begin
                    assert(remaining>=3 && remaining<=18);
                    assert(observe_state==4);
                    assert(observe_iteration==18-remaining);
                  end
                endcase
            end
            if(observe_state==1) begin
                assert(short_path==(expected_abs_a<expected_abs_b));
                assert(observe_abs_a==expected_abs_a);
                assert(observe_abs_b==expected_abs_b);
            end
            if(observe_state==2) begin
                assert(observe_magnitude_a==expected_abs_a);
                assert(observe_magnitude_b==expected_abs_b);
                assert(short_path==(expected_abs_a<expected_abs_b));
            end
        end
    end

    end endgenerate
endmodule
