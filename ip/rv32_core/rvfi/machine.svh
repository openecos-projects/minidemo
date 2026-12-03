    // Independent instruction validity/address/trap predicates come from the
    // pinned RVFI ISA models. SYSTEM/FENCE encodings supplement that selection.
    // Re-decode the saved raw instruction only to establish register-transfer
    // invariants. The independent ISA predicates below remain the specification.
    wire [31:0] machine_expanded,machine_dec_insn,machine_dec_imm;
    wire machine_compressed_bad;
    wire [4:0] machine_dec_rs1,machine_dec_rs2,machine_dec_rd;
    wire [3:0] machine_dec_alu;
    wire [1:0] machine_dec_asel;
    wire machine_dec_write,machine_dec_bimm,machine_dec_branch,machine_dec_jal,machine_dec_jalr;
    wire machine_dec_load,machine_dec_store,machine_dec_muldiv,machine_dec_fencei;
    wire machine_dec_ecall,machine_dec_ebreak,machine_dec_mret,machine_dec_csr,machine_dec_bad;
    rv32_decompress machine_expand(.c(x_raw[15:0]),.expanded(machine_expanded),.illegal(machine_compressed_bad));
    assign machine_dec_insn=x_raw[1:0]!=3 ? machine_expanded:x_raw;
    rv32_decode machine_decode(.insn(machine_dec_insn),
        .rs1(machine_dec_rs1),.rs2(machine_dec_rs2),.rd(machine_dec_rd),.use_rs1(),.use_rs2(),
        .rd_write(machine_dec_write),.immediate(machine_dec_imm),.alu_op(machine_dec_alu),
        .alu_a_sel(machine_dec_asel),.alu_b_imm(machine_dec_bimm),.branch(machine_dec_branch),
        .jal(machine_dec_jal),.jalr(machine_dec_jalr),.load_op(machine_dec_load),.store_op(machine_dec_store),
        .muldiv(machine_dec_muldiv),.fence(),.fence_i(machine_dec_fencei),.ecall(machine_dec_ecall),
        .ebreak(machine_dec_ebreak),.mret(machine_dec_mret),.wfi(),.csr(machine_dec_csr),.illegal(machine_dec_bad));
    wire machine_isa_valid,machine_isa_trap;
    wire [31:0] machine_isa_addr;
    wire [3:0] machine_read_mask,machine_write_mask;
    rvfi_isa_rv32imc machine_isa(
        .rvfi_valid(1'b1),.rvfi_insn(x_raw),.rvfi_pc_rdata(x_pc),
        .rvfi_rs1_rdata(x_src1),.rvfi_rs2_rdata(x_src2),.rvfi_mem_rdata(32'b0),
        .rvfi_csr_misa_rdata(csr_live_misa),.spec_valid(machine_isa_valid),.spec_trap(machine_isa_trap),
        .spec_mem_addr(machine_isa_addr),.spec_mem_rmask(machine_read_mask),.spec_mem_wmask(machine_write_mask)
    );
    wire machine_fence=x_raw[6:0]==7'h0f && (x_raw[14:12]==0 || x_raw[14:12]==1);
    wire machine_system=x_raw==32'h00000073 || x_raw==32'h00100073 ||
        x_raw==32'h30200073 || x_raw==32'h10500073 || x_raw==32'h00009002;
    wire machine_encoding=machine_isa_valid || machine_system || machine_fence || formal_csr(x_raw);
    wire [3:0] machine_mask=machine_read_mask|machine_write_mask;
    wire [31:0] machine_address=machine_isa_addr |
        (machine_mask[0] ? 32'd0 : machine_mask[1] ? 32'd1 : machine_mask[2] ? 32'd2 : 32'd3);
    wire machine_csr_bad=formal_csr(x_raw) && (!formal_implemented(x_raw[31:20]) ||
        (x_raw[31:30]==3 && (x_raw[13:12]==1 || x_raw[19:15]!=0)));
    reg machine_x_trap;
    reg [31:0] machine_x_cause,machine_x_value;
    always @*begin
        machine_x_trap=1;machine_x_cause=0;machine_x_value=0;
        if(x_ifault)begin machine_x_cause=1;machine_x_value=x_fault_addr;end
        else if(!machine_encoding || machine_csr_bad)begin machine_x_cause=2;machine_x_value=x_raw;end
        else if(x_raw==32'h00100073 || x_raw==32'h00009002)begin machine_x_cause=3;machine_x_value=x_pc;end
        else if(x_raw==32'h00000073)machine_x_cause=11;
        else if(machine_isa_valid && machine_isa_trap)begin
            machine_x_cause=machine_write_mask!=0 ? 6:4;machine_x_value=machine_address;
        end else machine_x_trap=0;
    end
    wire [31:0] machine_pending_bits=csr_live_mie &
        {20'b0,irq_external,3'b0,irq_timer,3'b0,irq_software,3'b0};
    wire machine_pending=csr_live_mstatus[3] && (|machine_pending_bits);
    wire [31:0] machine_irq_cause=machine_pending_bits[11] ? 32'h8000000b :
        machine_pending_bits[3] ? 32'h80000003:32'h80000007;
    wire machine_idle=!x_valid && !m_valid && !w_valid;
    wire machine_irq=machine_idle && machine_pending;
    wire [31:0] machine_vector=(csr_live_mtvec&32'hfffffffc)+
        (csr_live_mtvec[1:0]==1 ? (machine_irq_cause&32'h7fffffff)*4 : 32'b0);
    reg [31:0] machine_committed_pc;
    reg machine_m_trap,machine_m_store,machine_m_memory,machine_m_plain_system;
    reg [31:0] machine_m_cause,machine_m_value,machine_m_address;
    reg machine_w_valid,machine_w_irq,machine_w_trap,machine_w_plain_system;
    reg [31:0] machine_w_cause,machine_w_value,machine_w_pc,machine_w_target;
    wire machine_m_access=machine_m_memory && !machine_m_trap && m_sent && d_rsp_valid && d_rsp_error;
    always @(posedge clk)begin
        if(reset)begin
            machine_committed_pc<=RESET_PC;machine_w_valid<=0;
        end else begin
            if(trace_valid)machine_committed_pc<=trace_next_pc;
            if(x_fire)begin
                machine_m_trap<=machine_x_trap;machine_m_cause<=machine_x_cause;machine_m_value<=machine_x_value;
                machine_m_store<=machine_isa_valid && machine_write_mask!=0;
                machine_m_memory<=machine_isa_valid && machine_mask!=0;
                machine_m_address<=machine_address;
                machine_m_plain_system<=machine_fence || x_raw==32'h10500073;
            end
            machine_w_valid<=m_fire || machine_irq;
            if(m_fire)begin
                machine_w_irq<=0;machine_w_trap<=machine_m_trap || machine_m_access;
                machine_w_cause<=machine_m_access ? (machine_m_store ? 7:5) : machine_m_trap ? machine_m_cause:0;
                machine_w_value<=machine_m_access ? machine_m_address : machine_m_trap ? machine_m_value:0;
                machine_w_pc<=m_pc;machine_w_target<=csr_live_mtvec&32'hfffffffc;
                machine_w_plain_system<=machine_m_plain_system;
            end else if(machine_irq)begin
                machine_w_irq<=1;machine_w_trap<=1;machine_w_cause<=machine_irq_cause;machine_w_value<=0;
                machine_w_pc<=machine_committed_pc;machine_w_target<=machine_vector;machine_w_plain_system<=0;
            end
        end
        if(formal_initialized && !reset)begin
            assert(!f_pc[0]);assert(!return_pc[0]);
            assert(!csr_live_mtvec[1]);
            if(redirect)assert(!redirect_pc[0]);
            assert(!machine_committed_pc[0]);
            assert(irq_pending==machine_pending);
            if(machine_pending)assert(irq_cause==machine_irq_cause);
            assert(irq_fire==machine_irq);
            if(irq_fire)assert(redirect && redirect_pc==machine_vector && !d_req_valid);
            if(trace_valid)assert(architectural_pc==trace_next_pc);
            else assert(architectural_pc==machine_committed_pc);
            if(x_valid)begin
                assert(x_short==(x_raw[1:0]!=3));assert(x_insn==machine_dec_insn);
                assert(x_imm==machine_dec_imm && x_aluop==machine_dec_alu);
                assert(x_asel==machine_dec_asel && x_bimm==machine_dec_bimm);
                assert(x_rs1==machine_dec_rs1 && x_rs2==machine_dec_rs2 && x_rd==machine_dec_rd);
                assert(x_write==(machine_dec_write && machine_dec_rd!=0));
                assert({x_branch,x_jal,x_jalr,x_load,x_store,x_muldiv,x_fencei,x_ecall,x_ebreak,x_mret,x_csr}==
                       {machine_dec_branch,machine_dec_jal,machine_dec_jalr,machine_dec_load,machine_dec_store,
                        machine_dec_muldiv,machine_dec_fencei,machine_dec_ecall,machine_dec_ebreak,machine_dec_mret,machine_dec_csr});
                assert(x_illegal==(machine_dec_bad || (x_raw[1:0]!=3 && machine_compressed_bad)));
                assert(!x_pc[0]);assert(x_illegal==!machine_encoding);
                if(x_branch || x_jal)assert(!x_imm[0]);
                if(!x_trap)assert(!x_nextpc[0]);
                assert(x_ecall==(x_raw==32'h00000073));
                assert(x_ebreak==(x_raw==32'h00100073 || x_raw==32'h00009002));
                assert(x_trap==machine_x_trap);
                if(machine_x_trap)begin assert(x_cause==machine_x_cause);assert(x_tval==machine_x_value);end
                if(!machine_x_trap)begin
                    assert(x_load==(machine_isa_valid && machine_read_mask!=0));
                    assert(x_store==(machine_isa_valid && machine_write_mask!=0));
                end
                if(machine_isa_valid)begin
                    assert(x_load==(machine_read_mask!=0));assert(x_store==(machine_write_mask!=0));
                    if(machine_mask!=0)begin
                        assert(alu_result==machine_address);
                        assert(!x_muldiv && !x_csr && !x_jal && !x_jalr);
                        assert(x_result==machine_address);
                    end
                end
                if(machine_fence || x_raw==32'h10500073)begin
                    assert(!x_write && !x_load && !x_store && !x_csr && !x_mret && !x_muldiv);
                    if(x_fire)begin
                        assert(!m_valid || m_done);
                        if(!machine_x_trap)assert(x_nextpc==x_pc+4);
                    end
                end
                if(x_fire && !machine_x_trap && machine_fence && x_raw[14:12]==1)
                    assert(redirect && redirect_pc==x_pc+4);
            end
            if(m_valid)begin
                assert(!m_pc[0]);assert(m_trap==machine_m_trap);
                if(!m_trap)assert(!m_nextpc[0]);
                if(!m_trap)begin
                    assert(m_store==machine_m_store);
                    assert((m_load || m_store)==machine_m_memory);
                end
                if(m_trap)begin assert(!d_req_valid && !m_write);assert(m_cause==machine_m_cause);assert(m_tval==machine_m_value);end
                if(machine_m_memory)assert(m_result==machine_m_address);
                if(machine_m_plain_system)assert(!m_load && !m_store && !m_write);
            end
            assert(trace_valid==machine_w_valid);
            if(trace_valid)begin
                assert(trace_interrupt==machine_w_irq && trace_trap==machine_w_trap);
                assert(trace_cause==machine_w_cause && trace_tval==machine_w_value);
                assert(trace_pc==machine_w_pc && !trace_pc[0] && !trace_next_pc[0]);
                if(machine_w_trap)begin
                    assert(trace_next_pc==machine_w_target);
                    assert(trace_rd==0 && trace_rd_data==0 && trace_mem_rmask==0 && trace_mem_wmask==0);
                end
                if(machine_w_plain_system && !machine_w_trap)assert(trace_next_pc==trace_pc+4 && trace_rd==0);
            end
        end
    end
