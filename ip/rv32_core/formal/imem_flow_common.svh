// Observation and assertions only; the stock checker supplies memory assumptions.

    wire [31:0] formal_addr;
    FORMAL_DATA_DECL
    FORMAL_PREV_DECL
    wire [31:0] formal_plus2=formal_addr+2,formal_minus2=formal_addr-2;
    function automatic formal_word_ok(input [31:0] address,data,input error);
        reg ok;
        begin
            ok=1;
            if(!formal_addr[0])begin
                if(FORMAL_FAULT)begin
                    if(address=={formal_addr[31:2],2'b0})ok=ok && error;
                    if(formal_prev32 && address=={formal_minus2[31:2],2'b0})
                        ok=ok && ((formal_minus2[1] ? data[17:16] : data[1:0])==3);
                end else begin
                    if(address=={formal_addr[31:2],2'b0})
                        ok=ok && !error && ((formal_addr[1] ? data[31:16] : data[15:0])==formal_data);
                    if(formal_data[1:0]==3 && address=={formal_plus2[31:2],2'b0})ok=ok && !error;
                end
            end
            formal_word_ok=ok;
        end
    endfunction
    function automatic formal_inst_ok(input [31:0] pc,raw,input error);
        reg ok;
        begin
            ok=1;
            if(FORMAL_FAULT)begin
                if(pc==formal_addr || (pc+2==formal_addr && formal_prev32))ok=ok && error;
            end else begin
                if(pc==formal_addr)ok=ok && !error && raw[15:0]==formal_data;
                if(pc+2==formal_addr && raw[1:0]==3 && !error)ok=ok && raw[31:16]==formal_data;
            end
            formal_inst_ok=ok;
        end
    endfunction
