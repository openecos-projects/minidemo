    function automatic formal_m(input [31:0] insn);
        formal_m=insn[31:25]==1 && insn[6:0]==7'h33;
    endfunction
    wire formal_mul_active,formal_div_active;
    wire [31:0] formal_latched_mul_a,formal_latched_mul_b,formal_latched_div_a,formal_latched_div_b;
    wire formal_latched_sa,formal_latched_sb,formal_latched_na,formal_latched_nb,formal_latched_rem;
    wire formal_mul_accept,formal_div_accept,formal_mul_ready,formal_div_ready;
    wire [31:0] formal_mul_a,formal_mul_b,formal_div_a,formal_div_b;
    wire formal_mul_sa,formal_mul_sb,formal_div_signed,formal_div_remainder;
    wire [63:0] formal_product;
    wire [31:0] formal_division;
    wire [2:0] formal_unit_op;
    reg formal_initialized=0,formal_busy;
    reg [31:0] formal_a,formal_b,formal_insn,formal_pc;
    reg [2:0] formal_op;
    wire formal_accept=formal_mul_accept || formal_div_accept;
    reg formal_m_valid,formal_w_valid;
    reg [31:0] formal_m_a,formal_m_b,formal_m_result,formal_m_insn,formal_m_pc;
    reg [31:0] formal_w_a,formal_w_b,formal_w_result,formal_w_insn,formal_w_pc;
    wire [31:0] formal_engine_result=formal_op[2] ? formal_division :
        formal_op==0 ? formal_product[31:0] : formal_product[63:32];
    always @(posedge clk)begin
        formal_initialized<=1;
        if(!formal_initialized)assume(reset);
        if(reset || trap_fire)formal_busy<=0;
        else begin
            if(formal_accept)begin
                formal_busy<=1;formal_op<=x_insn[14:12];formal_pc<=x_pc;formal_insn<=x_raw;
                formal_a<=formal_mul_accept ? formal_mul_a : formal_div_a;
                formal_b<=formal_mul_accept ? formal_mul_b : formal_div_b;
            end
            if(x_fire && x_muldiv)formal_busy<=0;
        end
        if(reset)begin formal_m_valid<=0;formal_w_valid<=0;end
        else begin
            formal_w_valid<=m_fire && formal_m_valid && !m_exception;
            if(m_fire && formal_m_valid && !m_exception)begin
                formal_w_a<=formal_m_a;formal_w_b<=formal_m_b;formal_w_result<=formal_m_result;
                formal_w_insn<=formal_m_insn;formal_w_pc<=formal_m_pc;
            end
            if(m_ready)begin
                formal_m_valid<=x_fire && x_muldiv && !x_trap;
                if(x_fire && x_muldiv && !x_trap)begin
                    formal_m_a<=formal_a;formal_m_b<=formal_b;formal_m_result<=formal_engine_result;
                    formal_m_insn<=formal_insn;formal_m_pc<=formal_pc;
                end
            end
        end
        if(formal_initialized && !reset)begin
            assert(!(formal_mul_accept && formal_div_accept));
            assert(formal_busy==(formal_mul_active || formal_div_active));
            assert(!(formal_mul_active && formal_div_active));
            if(formal_busy)begin
                assert(formal_div_active==formal_op[2]);assert(formal_mul_active==!formal_op[2]);
            end
            if(formal_accept)begin
                assert(!formal_busy);assert(x_valid && x_muldiv && !m_valid && !w_valid);
                if(formal_mul_accept)begin
                    assert(!x_insn[14]);assert(formal_mul_a==x_src1 && formal_mul_b==x_src2);
                    assert(formal_mul_sa==(x_insn[14:12]==1 || x_insn[14:12]==2));
                    assert(formal_mul_sb==(x_insn[14:12]==1));
                end
                if(formal_div_accept)begin
                    assert(x_insn[14]);assert(formal_div_a==x_src1 && formal_div_b==x_src2);
                    assert(formal_div_signed==!x_insn[12]);assert(formal_div_remainder==x_insn[13]);
                end
            end
            if(x_valid && x_write)assert(x_rd!=0);
            if(m_valid && m_write)assert(m_rd!=0);
            if(w_write)assert(w_valid && w_rd!=0);
            assert(m_forward==(m_valid && m_write && !m_load));
            if(formal_busy)begin
                assert(!m_valid && !w_valid);
                assert(x_valid && x_muldiv);assert(x_raw==formal_insn && x_pc==formal_pc);
                assert(x_insn[14:12]==formal_op && formal_unit_op==formal_op);
                assert(x_src1==formal_a && x_src2==formal_b);
                if(formal_op[2])begin
                    assert(formal_latched_div_a==formal_a && formal_latched_div_b==formal_b);
                    assert(formal_latched_na==(!formal_op[0] && formal_a[31]));
                    assert(formal_latched_nb==(!formal_op[0] && formal_b[31]));
                    assert(formal_latched_rem==formal_op[1]);
                end else begin
                    assert(formal_latched_mul_a==formal_a && formal_latched_mul_b==formal_b);
                    assert(formal_latched_sa==(formal_op==1 || formal_op==2));
                    assert(formal_latched_sb==(formal_op==1));
                end
            end
            if(x_valid)begin
                assert(x_muldiv==formal_m(x_raw));
                if(x_muldiv)begin
                    assert(x_insn==x_raw && !x_short);
                    assert(x_trap==x_ifault);
                    if(x_ifault)assert(x_cause==1);
                    assert(!x_load && !x_store && !x_branch && !x_jal && !x_jalr && !x_csr && !x_mret);
                    assert(x_rs1==x_raw[19:15] && x_rs2==x_raw[24:20] && x_rd==x_raw[11:7]);
                    assert(x_write==(x_rd!=0));
                end
            end
            if(x_fire && x_muldiv && !x_trap)begin
                assert(formal_busy);
                assert(formal_op[2] ? formal_div_ready : formal_mul_ready);
                assert(md_result==formal_engine_result);
            end
            assert(formal_m_valid==(m_valid && formal_m(m_raw) && !m_trap));
            if(formal_m_valid)begin
                assert(m_raw==formal_m_insn && m_pc==formal_m_pc);
                assert(m_r1==formal_m_a && m_r2==formal_m_b);assert(m_result==formal_m_result);
                assert(!m_load && !m_store);assert(m_rd==m_raw[11:7] && m_write==(m_rd!=0));
                assert(m_rs1==m_raw[19:15] && m_rs2==m_raw[24:20]);
                assert(m_nextpc==m_pc+4);
            end
            assert(formal_w_valid==(trace_valid && !trace_interrupt && !trace_trap && formal_m(trace_insn)));
            if(formal_w_valid)begin
                assert(trace_insn==formal_w_insn && trace_pc==formal_w_pc);
                assert(trace_rs1_data==formal_w_a && trace_rs2_data==formal_w_b);
                assert(trace_rs1==trace_insn[19:15] && trace_rs2==trace_insn[24:20]);
                assert(trace_rd==trace_insn[11:7]);
                assert(trace_rd_data==(trace_rd==0 ? 32'b0 : formal_w_result));
                assert(trace_next_pc==trace_pc+4);assert(trace_mem_rmask==0 && trace_mem_wmask==0);
            end
        end
    end

    reg formal_aborted=0,formal_saw_previous;
    reg [2:0] formal_previous_op;
    always @(posedge clk)begin
        if(reset && formal_initialized && formal_busy)formal_aborted<=1;
        if(reset)formal_saw_previous<=0;
        else if(formal_w_valid)begin formal_saw_previous<=1;formal_previous_op<=formal_w_insn[14:12];end
        if(formal_initialized && !reset)begin
            for(integer op_index=0;op_index<8;op_index=op_index+1)
                cover(formal_w_valid && trace_rd!=0 && trace_insn[14:12]==op_index);
            cover(formal_w_valid && trace_rd==0);
            cover(formal_w_valid && formal_w_insn[14] && formal_w_b==0);
            cover(formal_w_valid && formal_w_insn[14:12]==5 && formal_w_b!=0 && formal_w_a>=formal_w_b);
            cover(formal_w_valid && formal_w_insn[14:12]==4 && formal_w_a==32'h80000000 && formal_w_b==32'hffffffff);
            cover(formal_w_valid && formal_saw_previous && formal_previous_op[2]!=formal_w_insn[14]);
            cover(formal_w_valid && formal_aborted);
        end
    end
