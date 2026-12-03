// Verification-only core decode, serialization and retirement invariants.
    reg formal_initialized=0;
    function automatic formal_csr(input [31:0] insn);
        formal_csr=insn[6:0]==7'h73 && insn[13:12]!=0;
    endfunction
    wire formal_m_legal=formal_implemented(m_raw[31:20]) && !(m_raw[31:30]==3 && (m_raw[13:12]==1 || m_raw[19:15]!=0));
    wire [31:0] formal_m_operand=m_raw[14] ? {27'b0,m_raw[19:15]} : m_r1;
    wire [31:0] formal_m_data=m_raw[13:12]==1 ? formal_m_operand :
        m_raw[13:12]==2 ? m_result|formal_m_operand : m_result&~formal_m_operand;
    reg formal_w_csr,formal_w_mret;
    reg [31:0] formal_w_old,formal_w_data,formal_w_insn,formal_w_pc;
    always @(posedge clk)begin
        formal_initialized<=1;
        if(!formal_initialized)assume(reset);
        if(reset)begin formal_w_csr<=0;formal_w_mret<=0;end
        else begin
            formal_w_csr<=m_fire && m_csr;formal_w_mret<=m_fire && m_mret;
            if(m_fire)begin
                formal_w_old<=m_result;formal_w_data<=m_csr_data;formal_w_insn<=m_raw;formal_w_pc<=m_pc;
            end
        end
        if(formal_initialized && !reset)begin
            if(x_valid)begin
                assert(x_csr==formal_csr(x_raw));
                assert(x_mret==(x_raw==32'h30200073));
                if(x_csr || x_mret)begin
                    assert(x_insn==x_raw && !x_short);
                    assert(!x_load && !x_store && !x_branch && !x_jal && !x_jalr && !x_muldiv);
                    if(x_fire)assert(!m_valid && !w_valid);
                end
                if(x_csr)begin
                    assert(x_rd==x_raw[11:7]);assert(x_write==(x_rd!=0));
                    assert(x_rs1==(x_raw[14] ? 5'b0:x_raw[19:15]));
                    assert(x_trap==(x_ifault || csr_illegal));
                    if(x_ifault)assert(x_cause==1);
                    else if(csr_illegal)assert(x_cause==2);
                end
            end
            if(m_valid)begin
                assert(m_csr==formal_csr(m_raw));
                assert(m_mret==(m_raw==32'h30200073));
                if(m_csr || m_mret)begin
                    assert(!x_valid && !w_valid);
                    assert(m_insn==m_raw && !m_load && !m_store);
                    assert(m_fire);
                end
                if(m_csr)begin
                    assert(m_csr_write==(m_raw[13:12]==1 || m_raw[19:15]!=0));
                    assert(m_csr_data==formal_m_data);
                    assert(m_result==formal_read_ex);
                    assert(m_nextpc==m_pc+4);
                    assert(m_rd==m_raw[11:7]);assert(m_rs1==(m_raw[14] ? 5'b0:m_raw[19:15]));
                    assert(m_write==(!m_trap && m_rd!=0));
                    if(m_trap && m_cause!=1)assert(!formal_m_legal && m_cause==2);
                    if(!m_trap)assert(formal_m_legal);
                end
                if(m_mret && !m_trap)assert(m_nextpc==csr_live_mepc);
            end
            assert(formal_w_csr==(trace_valid && !trace_interrupt && formal_csr(trace_insn)));
            assert(formal_w_mret==(trace_valid && !trace_interrupt && trace_insn==32'h30200073));
            if(formal_w_csr || formal_w_mret)begin
                assert(!m_valid && !x_valid);
                assert(trace_insn==formal_w_insn && trace_pc==formal_w_pc);
            end
            if(formal_w_csr && !trace_trap)begin
                assert(trace_rd==trace_insn[11:7]);
                assert(trace_rd_data==(trace_rd==0 ? 32'b0:formal_w_old));
                assert(trace_next_pc==trace_pc+4);
                assert(trace_rs1==(trace_insn[14] ? 5'b0:trace_insn[19:15]));
            end
            if(x_valid && x_write)assert(x_rd!=0);
            if(m_valid && m_write)assert(m_rd!=0);
            if(w_write)assert(w_valid && w_rd!=0);
        end
    end
