// Observation and assertions only; the stock checker supplies memory assumptions.

    wire [31:0] formal_expected;
    wire [31:0] formal_qpc[3],formal_qdata[3];
    wire formal_qerror[3];
    for(genvar index=0;index<3;index=index+1)begin
        assign formal_qpc[index]=head[0] ? queue_pc[index] : head[1] ? queue_pc[(index+1)%3] : queue_pc[(index+2)%3];
        assign formal_qdata[index]=head[0] ? queue_data[index] : head[1] ? queue_data[(index+1)%3] : queue_data[(index+2)%3];
        assign formal_qerror[index]=head[0] ? queue_error[index] : head[1] ? queue_error[(index+1)%3] : queue_error[(index+2)%3];
    end
    always @(posedge clk)if(!reset)begin
        assert(count<=3);
        assert($onehot(head) && $onehot(tail));
        case(count)
            0,3:assert(tail==head);
            1:assert(tail=={head[1:0],head[2]});
            2:assert(tail=={head[0],head[2:1]});
        endcase
        assert({1'b0,count}+{2'b0,pending}+{2'b0,held}<=3);
        assert(!(pending && held));
        assert(next_pc[1:0]==0);
        if(pending)assert(pending_pc[1:0]==0);
        if(held)assert(held_pc[1:0]==0);
        if(pending && !pending_killed)assert(pending_pc==formal_expected+{28'b0,count,2'b0});
        if(held && !held_killed)assert(held_pc==formal_expected+{28'b0,count,2'b0});
        assert(next_pc==formal_expected+{28'b0,count,2'b0}+((pending && !pending_killed) ? 32'd4 : 32'd0));
        for(integer index=0;index<3;index=index+1)if(count>index)begin
            assert(formal_qpc[index]==formal_expected+32'(4*index));
            assert(formal_word_ok(formal_qpc[index],formal_qdata[index],formal_qerror[index]));
        end
        if(inst_valid)begin assert(inst_pc==formal_expected);assert(formal_word_ok(inst_pc,inst_data,inst_error));end
    end

    always @(posedge clk)if(!reset)begin
        cover(receive && pending_killed);
        cover(held && held_killed && accept);
    end
