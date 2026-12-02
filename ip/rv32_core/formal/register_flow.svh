// Observational invariants; no instruction, operand, wait or IRQ assumptions.
    // A single arbitrary architectural register is sufficient: all 32 choices
    // are universally quantified. The stock task binds this observation only
    // to the original checker's equally arbitrary register selector.
    FORMAL_INDEX_DECL

    wire [31:0] formal_rf;
    reg formal_initialized=0,formal_known;
    reg [31:0] formal_value;
    wire formal_w_hit=w_valid && w_write && w_rd==formal_index;
    wire formal_m_hit=m_valid && m_write && m_rd==formal_index;
    wire formal_m_forward=formal_m_hit && !m_load;
    wire [31:0] formal_after_w=formal_w_hit ? w_result : formal_value;
    wire [31:0] formal_before_x=formal_m_forward ? m_result : formal_after_w;
    reg formal_saw_load_stall,formal_saw_flush,formal_saw_reset;
    initial formal_saw_reset=0;
    always @(posedge clk)begin
        if(reset && formal_initialized && (x_valid || m_valid))formal_saw_reset<=1;
        if(reset)begin formal_saw_load_stall<=0;formal_saw_flush<=0;end
        else begin
            if(x_valid && load_hazard)formal_saw_load_stall<=1;
            if(redirect)formal_saw_flush<=1;
        end

        formal_initialized<=1;
        if(!formal_initialized)assume(reset);
        if(reset)begin formal_known<=formal_index==0;formal_value<=0;end
        else if(trace_valid && !trace_trap && trace_rd==formal_index && formal_index!=0)begin
            formal_value<=trace_rd_data;formal_known<=1;
        end
        if(formal_initialized && !reset)begin
            if(formal_index==0)begin assert(formal_known);assert(formal_value==0);end
            if(formal_known)assert(formal_rf==formal_value);
            if(x_valid && x_write)assert(x_rd!=0 && !x_store);
            if(m_valid && m_write)assert(m_rd!=0 && !m_store);
            assert(m_forward==(m_valid && m_write && !m_load));
            if(w_write)assert(w_valid && !w_trap && w_rd!=0);
            if(!x_valid && m_valid && !m_ready)assert(x_rd==m_rd);
            if(x_valid && m_valid)begin
                assert(x_mem_hit1==(x_rs1==m_rd));assert(x_mem_hit2==(x_rs2==m_rd));
            end
            if(x_valid && w_valid)begin
                assert(x_wb_hit1==(x_rs1==w_rd));assert(x_wb_hit2==(x_rs2==w_rd));
            end
            if(x_valid && formal_known && !formal_m_hit && !formal_w_hit)begin
                if(x_rs1==formal_index)assert(x_src1==formal_value);
                if(x_rs2==formal_index)assert(x_src2==formal_value);
            end
            if(x_fire && (formal_known || formal_w_hit || formal_m_forward))begin
                if(x_rs1==formal_index)assert(x_src1==formal_before_x);
                if(x_rs2==formal_index)assert(x_src2==formal_before_x);
            end
            if(m_valid && (formal_known || formal_w_hit))begin
                if(m_rs1==formal_index)assert(m_r1==formal_after_w);
                if(m_rs2==formal_index)assert(m_r2==formal_after_w);
            end
            if(trace_valid && !trace_interrupt && formal_known)begin
                if(trace_rs1==formal_index)assert(trace_rs1_data==formal_value);
                if(trace_rs2==formal_index)assert(trace_rs2_data==formal_value);
            end
            if(!FORMAL_STOCK)begin
            cover(trace_valid && !trace_trap && trace_rd==formal_index && formal_index!=0);
            cover(x_fire && formal_w_hit && x_rs1==formal_index && !formal_m_hit && formal_index!=0);
            cover(x_fire && formal_m_forward && x_rs2==formal_index && formal_index!=0);
            cover(trace_valid && !trace_trap && formal_known && trace_rs1==formal_index && formal_index!=0);
            cover(trace_valid && !trace_trap && formal_known && trace_rs2==formal_index && formal_index!=0);
            cover(trace_valid && !trace_trap && formal_saw_load_stall);
            cover(trace_valid && !trace_trap && formal_saw_flush);
            cover(trace_valid && !trace_trap && formal_saw_reset);
            cover(trace_valid && trace_trap && !trace_interrupt);
            cover(trace_valid && !trace_trap && formal_index==0 && trace_rs1==0 && trace_rs2==0);
            end
        end
    end
