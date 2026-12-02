// External bus/consumer scoreboard, with a four-entry circular reference FIFO.
// Data and error values are arbitrary on every response, including repeated PCs.
module fetch_order #(parameter DEPTH=2)(input clk);
    (* anyseq *) reg reset,redirect,req_ready,rsp_valid,inst_ready,rsp_error;
    (* anyseq *) reg [31:0] redirect_pc,rsp_data;
    wire req_valid,rsp_ready,inst_valid,inst_error;
    wire [31:0] req_addr,inst_pc,inst_data;
    wire [1:0] observe_count;
    wire [2:0] observe_head,observe_tail;
    wire observe_pending,observe_pending_killed,observe_held,observe_held_killed;
    wire [31:0] observe_pending_pc,observe_held_pc,observe_next_pc;
    wire [32*DEPTH-1:0] observe_queue_pc,observe_queue_data;
    wire [DEPTH-1:0] observe_queue_error;
    rv32_fetch dut(.*);

    reg initialized=0;
    reg active,request_held,killed,request_killed;
    reg [31:0] bus_addr,expected_pc;
    reg [1:0] read_index,write_index,model_count;
    reg [31:0] data_model[4];
    reg error_model[4];
    wire accept=req_valid && req_ready;
    wire receive=rsp_valid && rsp_ready;
    wire consume=inst_valid && inst_ready;
    wire enqueue=receive && !killed;
    reg saw_redirect,saw_blocked_redirect,saw_killed_response;
    always @(posedge clk)begin
        initialized<=1;
        if(!initialized)assume(reset);
        assume(!rsp_valid || active);
        if(reset)begin
            active<=0;request_held<=0;killed<=0;request_killed<=0;
            expected_pc<=32'h30000000;read_index<=0;write_index<=0;model_count<=0;
            saw_redirect<=0;saw_blocked_redirect<=0;saw_killed_response<=0;
        end else begin
            if(receive)active<=0;
            if(accept)begin
                active<=1;bus_addr<=req_addr;
                killed<=redirect || (request_held && request_killed);
            end else if(redirect)killed<=1;
            request_held<=req_valid && !req_ready;
            if(req_valid && !req_ready)request_killed<=redirect || (request_held && request_killed);
            else request_killed<=0;
            if(redirect)begin
                expected_pc<=redirect_pc;read_index<=0;write_index<=0;model_count<=0;
                saw_redirect<=1;
                if(req_valid && !req_ready)saw_blocked_redirect<=1;
            end else begin
                if(consume)begin expected_pc<=expected_pc+4;read_index<=read_index+1'b1;end
                if(enqueue)begin
                    data_model[write_index]<=rsp_data;error_model[write_index]<=rsp_error;
                    write_index<=write_index+1'b1;
                end
                case({enqueue,consume})
                    2'b10:model_count<=model_count+1'b1;
                    2'b01:model_count<=model_count-1'b1;
                    default:;
                endcase
            end
            if(receive && killed)saw_killed_response<=1;
        end
        if(initialized)begin
            assert(observe_count==model_count);
            assert($onehot(observe_head) && $onehot(observe_tail));
            case(model_count)
                0,3:assert(observe_tail==observe_head);
                1:assert(observe_tail=={observe_head[1:0],observe_head[2]});
                2:assert(observe_tail=={observe_head[0],observe_head[2:1]});
            endcase
            assert(write_index==2'(read_index+model_count));
            assert({1'b0,observe_count}+{2'b0,observe_pending}+{2'b0,observe_held}<=DEPTH);
            assert(observe_pending==active);
            assert(observe_held==request_held);
            if(active)begin
                assert(observe_pending_pc==bus_addr);
                assert(observe_pending_killed==killed);
            end
            if(request_held)assert(observe_held_killed==request_killed);
            if(observe_pending && !killed)assert(bus_addr==expected_pc+{28'b0,model_count,2'b0});
            if(request_held && !request_killed)assert(observe_held_pc==expected_pc+{28'b0,model_count,2'b0});
            assert(observe_next_pc==expected_pc+{28'b0,model_count,2'b0}+((active && !killed) ? 32'd4 : 32'd0));
            for(integer index=0;index<DEPTH;index=index+1)if(model_count>index)begin
                assert(observe_queue_pc[index*32+:32]==expected_pc+32'(index*4));
                assert(observe_queue_data[index*32+:32]==data_model[2'(read_index+index)]);
                assert(observe_queue_error[index]==error_model[2'(read_index+index)]);
            end
            if(!reset)begin
                assert(inst_valid==(model_count!=0));
                if(inst_valid && !redirect)begin
                    assert(inst_pc==expected_pc);assert(inst_data==data_model[read_index]);
                    assert(inst_error==error_model[read_index]);
                end
                if(accept)assert(!active || receive);
                if(!$past(reset))begin
                    if($past(req_valid && !req_ready))begin assert(req_valid);assert(req_addr==$past(req_addr));end
                    if($past(inst_valid && !inst_ready && !redirect))begin
                        assert(inst_valid);assert(inst_pc==$past(inst_pc));
                        assert(inst_data==$past(inst_data));assert(inst_error==$past(inst_error));
                    end
                end
            end
            cover(model_count==DEPTH);
            cover(saw_redirect && inst_valid && inst_ready && !redirect);
            cover(saw_blocked_redirect && saw_killed_response && inst_valid && inst_ready && !redirect);
            cover(receive && consume && accept && !redirect);
            cover(inst_valid && inst_error && !redirect);
        end
    end
endmodule
