// Observation and assertions only; the stock checker supplies memory assumptions.

    wire [31:0] formal_word_pc;
    wire [31:0] formal_next_word={pc[31:2],2'b0}+{28'b0,count,2'b0};
    always @(posedge clk)if(!reset)begin
        assert(count<=2);assert(pc[0]==0);
        if(word_valid && !redirect)assert(formal_word_pc==formal_next_word);
        for(integer index=0;index<2;index=index+1)if(count>index)
            assert(formal_word_ok({pc[31:2],2'b0}+32'(4*index),words[index],errors[index]));
        if(inst_valid)assert(formal_inst_ok(inst_pc,inst_raw,inst_error));
    end
