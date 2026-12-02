// Observation and assertions only; the stock checker supplies memory assumptions.

    wire formal_fetch_pending;
    wire [31:0] formal_fetch_pc;
    reg [31:0] formal_bus_addr;
    always @(posedge clock)begin
        if(i_accept)formal_bus_addr<=i_req_addr;
        if(!reset)begin
            assert(i_pending==formal_fetch_pending);
            assert(i_req_addr[1:0]==0);
            if(i_accept)assert(formal_word_ok(i_req_addr,arbitrary_i_data,arbitrary_i_error));
            if(i_pending)begin
                assert(formal_fetch_pc==formal_bus_addr);
                assert(formal_word_ok(formal_bus_addr,i_data,i_error));
            end
        end
    end
