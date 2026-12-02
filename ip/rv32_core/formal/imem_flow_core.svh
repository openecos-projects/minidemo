// Observation and assertions only; the stock checker supplies memory assumptions.

    always @(posedge clk)if(!reset)begin
        assert(return_pc[0]==0);
        if(redirect)assert(redirect_pc[0]==0);
        if(f_valid)begin assert(f_pc[0]==0);assert(formal_inst_ok(f_pc,f_raw,f_error));end
        if(x_valid)begin assert(x_pc[0]==0);assert(formal_inst_ok(x_pc,x_raw,x_ifault));end
        if(m_valid)begin assert(m_pc[0]==0);assert(formal_inst_ok(m_pc,m_raw,m_trap && m_cause==1));end
        if(trace_valid && !trace_interrupt)begin
            assert(trace_pc[0]==0);assert(formal_inst_ok(trace_pc,trace_insn,trace_trap && trace_cause==1));
        end
    end

    reg formal_saw_wait,formal_saw_redirect;
    always @(posedge clk)begin
        if(reset)begin formal_saw_wait<=0;formal_saw_redirect<=0;end
        else begin
            if(i_req_valid && !i_req_ready)formal_saw_wait<=1;
            if(redirect)formal_saw_redirect<=1;
            if(trace_valid && !trace_interrupt)begin
                if(FORMAL_FAULT)begin
                    cover(trace_pc==formal_addr && trace_trap && trace_cause==1 && trace_tval==trace_pc);
                    cover(trace_pc[1] && trace_pc+2==formal_addr && formal_prev32 &&
                          trace_trap && trace_cause==1 && trace_tval==trace_pc+2);
                end else begin
                    cover(trace_pc==formal_addr && !trace_trap && trace_insn[1:0]!=3);
                    cover(trace_pc==formal_addr && !trace_trap && !trace_pc[1] && trace_insn[1:0]==3);
                    cover(trace_pc+2==formal_addr && !trace_trap && trace_pc[1] && trace_insn[1:0]==3);
                end
                cover(!trace_trap && formal_saw_wait);
                cover(!trace_trap && formal_saw_redirect);
            end
        end
    end
