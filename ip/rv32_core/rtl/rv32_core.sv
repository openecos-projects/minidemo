// In-order RV32I_Zicsr_Zifencei pipeline with precise M-mode traps and interrupts.
module rv32_core #(
    parameter logic [31:0] RESET_PC = 32'h30000000
) (
    input logic clk, reset,
    input logic irq_external, irq_timer, irq_software,
    output logic i_req_valid,
    input logic i_req_ready,
    output logic [31:0] i_req_addr,
    input logic i_rsp_valid,
    output logic i_rsp_ready,
    input logic [31:0] i_rsp_data,
    input logic i_rsp_error,
    output logic d_req_valid,
    input logic d_req_ready,
    output logic [31:0] d_req_addr, d_req_wdata,
    output logic d_req_write,
    output logic [3:0] d_req_wstrb, d_req_rmask,
    input logic d_rsp_valid,
    output logic d_rsp_ready,
    input logic [31:0] d_rsp_data,
    input logic d_rsp_error,
    output logic trace_valid,
    output logic [63:0] trace_order,
    output logic [31:0] trace_pc, trace_next_pc, trace_insn,
    output logic [4:0] trace_rs1, trace_rs2, trace_rd,
    output logic [31:0] trace_rs1_data, trace_rs2_data, trace_rd_data,
    output logic trace_trap,
    output logic trace_interrupt,
    output logic [31:0] trace_cause, trace_tval,
    output logic [31:0] trace_mem_addr, trace_mem_rdata, trace_mem_wdata,
    output logic [3:0] trace_mem_rmask, trace_mem_wmask
);
    logic f_valid, f_ready, f_error, redirect, f_short, f_illegal;
    logic [31:0] f_pc, f_insn, f_raw, f_fault_addr, redirect_pc;
    wire word_valid,word_ready,word_error;
    wire [31:0] word_pc,word_data;
    rv32_fetch #(.RESET_PC({RESET_PC[31:2],2'b0})) fetch (
        .clk(clk), .reset(reset), .redirect(redirect), .redirect_pc({redirect_pc[31:2],2'b0}),
        .req_valid(i_req_valid), .req_ready(i_req_ready), .req_addr(i_req_addr),
        .rsp_valid(i_rsp_valid), .rsp_ready(i_rsp_ready), .rsp_data(i_rsp_data), .rsp_error(i_rsp_error),
        .inst_valid(word_valid), .inst_ready(word_ready), .inst_pc(word_pc), .inst_data(word_data), .inst_error(word_error)
    );
    rv32_align #(.RESET_PC(RESET_PC)) aligner (
        .clk(clk),.reset(reset),.redirect(redirect),.redirect_pc(redirect_pc),
        .word_valid(word_valid),.word_ready(word_ready),.word_data(word_data),.word_error(word_error),
        .inst_valid(f_valid),.inst_ready(f_ready),.inst_pc(f_pc),.inst_raw(f_raw),.inst_expanded(f_insn),
        .inst_fault_addr(f_fault_addr),.inst_short(f_short),.inst_error(f_error),.inst_illegal(f_illegal)
    );

    logic [4:0] dec_rs1, dec_rs2, dec_rd;
    logic dec_use1, dec_use2, dec_write, dec_bimm;
    logic [31:0] dec_imm;
    logic [3:0] dec_alu;
    logic [1:0] dec_asel;
    logic dec_branch, dec_jal, dec_jalr, dec_load, dec_store, dec_muldiv;
    logic dec_fence, dec_fencei, dec_ecall, dec_ebreak, dec_mret, dec_wfi, dec_csr, dec_illegal;
    rv32_decode decode (
        .insn(f_insn), .rs1(dec_rs1), .rs2(dec_rs2), .rd(dec_rd),
        .use_rs1(dec_use1), .use_rs2(dec_use2), .rd_write(dec_write),
        .immediate(dec_imm), .alu_op(dec_alu), .alu_a_sel(dec_asel), .alu_b_imm(dec_bimm),
        .branch(dec_branch), .jal(dec_jal), .jalr(dec_jalr), .load_op(dec_load), .store_op(dec_store),
        .muldiv(dec_muldiv),
        .fence(dec_fence), .fence_i(dec_fencei), .ecall(dec_ecall), .ebreak(dec_ebreak),
        .mret(dec_mret), .wfi(dec_wfi), .csr(dec_csr), .illegal(dec_illegal)
    );

    logic x_valid, m_valid, w_valid;
    logic [31:0] x_pc, x_insn, x_raw, x_fault_addr, x_imm, x_r1, x_r2;
    logic x_short;
    logic [4:0] x_rs1, x_rs2, x_rd;
    logic x_write, x_bimm, x_branch, x_jal, x_jalr, x_load, x_store;
    logic x_fencei, x_ecall, x_ebreak, x_illegal, x_ifault, x_csr, x_mret, x_muldiv;
    logic [3:0] x_aluop;
    logic [1:0] x_asel;
    logic [31:0] m_pc, m_insn, m_raw, m_nextpc, m_result, m_r1, m_r2;
    logic [4:0] m_rs1, m_rs2, m_rd;
    logic m_write, m_load, m_store, m_trap, m_sent, m_csr, m_mret, m_csr_write;
    logic m_forward;
    logic [31:0] m_csr_data;
    logic [31:0] m_cause, m_tval, m_wdata;
    logic [3:0] m_mask;
    logic [31:0] w_result;
    logic [4:0] w_rd;
    logic w_write, w_trap;
    logic [31:0] rf_r1, rf_r2;
    wire wb_forward = w_write;
    wire wb_enable = wb_forward && !reset;
    rv32_regfile regfile (
        .clk(clk), .write_enable(wb_enable), .write_addr(w_rd), .write_data(w_result),
        .read_addr1(dec_rs1), .read_addr2(dec_rs2), .read_data1(rf_r1), .read_data2(rf_r2)
    );

    wire m_memory = (m_load || m_store) && !m_trap;
    wire m_response = m_sent && d_rsp_valid;
    wire m_done = !m_memory || m_response;
    wire m_fire = m_valid && m_done;
    wire m_ready = !m_valid || m_done;
    wire m_access_fault = m_memory && m_response && d_rsp_error;
    wire m_exception = m_trap || m_access_fault;
    wire trap_fire = m_fire && m_exception;
    logic irq_pending;
    logic [31:0] irq_cause, trap_vector, return_pc, architectural_pc;
    wire irq_fire = !reset && irq_pending && !x_valid && !m_valid && !w_valid;
    wire [31:0] vector_base = {trap_vector[31:2],2'b0};
    wire [31:0] interrupt_vector = vector_base + (trap_vector[0] ? {26'b0,irq_cause[3:0],2'b0} : 32'b0);
    wire [31:0] m_final_cause = m_access_fault ? (m_store ? 32'd7 : 32'd5) : m_cause;
    wire [31:0] m_final_tval = m_access_fault ? m_result : m_tval;
    wire [15:0] shifted_load = 16'(d_rsp_data >> {m_result[1:0],3'b0});
    logic [31:0] load_value;
    always_comb begin
        case (m_insn[14:12])
            3'b000: load_value={{24{shifted_load[7]}},shifted_load[7:0]};
            3'b001: load_value={{16{shifted_load[15]}},shifted_load[15:0]};
            3'b100: load_value={24'b0,shifted_load[7:0]};
            3'b101: load_value={16'b0,shifted_load[15:0]};
            default: load_value=d_rsp_data;
        endcase
    end
    wire [31:0] m_value = m_load ? load_value : m_result;
    assign d_req_valid = !reset && m_valid && m_memory && !m_sent;
    assign d_req_addr = {m_result[31:2],2'b0};
    assign d_req_write = m_store;
    assign d_req_wdata = m_wdata;
    assign d_req_wstrb = m_store ? m_mask : 4'b0;
    assign d_req_rmask = m_load ? m_mask : 4'b0;
    assign d_rsp_ready = !reset && m_valid && m_memory && m_sent;

    logic [31:0] x_src1, x_src2;
    logic x_mem_hit1,x_mem_hit2,x_wb_hit1,x_wb_hit2;
    wire [31:0] csr_operand = x_insn[14] ? {27'b0,x_insn[19:15]} : x_src1;
    wire csr_write = x_insn[13:12]==1 || x_insn[19:15]!=0;
    logic [31:0] csr_read;
    logic csr_illegal;
    wire [31:0] csr_new = x_insn[13:12]==1 ? csr_operand :
                         x_insn[13:12]==2 ? csr_read | csr_operand : csr_read & ~csr_operand;
    rv32_csr csrs (
        .clk(clk), .reset(reset), .read_addr(x_insn[31:20]), .access_write(csr_write),
        .read_data(csr_read), .illegal(csr_illegal),
        .write_enable(m_fire && m_csr && m_csr_write && !m_exception),
        .write_addr(m_insn[31:20]), .write_data(m_csr_data),
        .retired(m_fire && !m_exception),
        .trap_enter(trap_fire || irq_fire), .trap_pc(irq_fire ? architectural_pc : m_pc),
        .trap_cause(irq_fire ? irq_cause : m_final_cause), .trap_value(irq_fire ? 32'b0 : m_final_tval),
        .return_enter(m_fire && m_mret && !m_exception),
        .irq_external(irq_external), .irq_timer(irq_timer), .irq_software(irq_software),
        .irq_pending(irq_pending), .irq_cause(irq_cause), .trap_vector(trap_vector), .return_pc(return_pc)
    );
    always_comb begin
        x_src1=x_rs1==0 ? 32'b0 : x_r1;
        x_src2=x_rs2==0 ? 32'b0 : x_r2;
        if (wb_forward) begin
            if (x_wb_hit1) x_src1=w_result;
            if (x_wb_hit2) x_src2=w_result;
        end
        if (m_forward) begin
            if (x_mem_hit1) x_src1=m_result;
            if (x_mem_hit2) x_src2=m_result;
        end
    end
    wire [31:0] alu_a = x_asel==2 ? 32'b0 : x_asel==1 ? x_pc : x_src1;
    wire [31:0] alu_b = x_bimm ? x_imm : x_src2;
    logic [31:0] alu_result;
    rv32_alu alu (.a(alu_a), .b(alu_b), .op(x_aluop), .result(alu_result));
    logic branch_taken;
    always_comb begin
        case (x_insn[14:12])
            0: branch_taken=x_src1==x_src2;
            1: branch_taken=x_src1!=x_src2;
            4: branch_taken=$signed(x_src1)<$signed(x_src2);
            5: branch_taken=$signed(x_src1)>=$signed(x_src2);
            6: branch_taken=x_src1<x_src2;
            7: branch_taken=x_src1>=x_src2;
            default: branch_taken=0;
        endcase
    end
    wire taken = x_jal || x_jalr || (x_branch && branch_taken);
    wire [31:0] target_sum;
    rv32_add32 target_adder (.a(x_jalr ? x_src1 : x_pc), .b(x_imm), .cin(1'b0), .sum(target_sum));
    wire [31:0] target = x_jalr ? {target_sum[31:1],1'b0} : target_sum;
    wire [31:0] sequential_pc;
    rv32_add32 sequential_adder (.a(x_pc), .b(x_short ? 32'd2 : 32'd4), .cin(1'b0), .sum(sequential_pc));
    logic md_ready;
    logic [31:0] md_result;
    wire [31:0] x_result = x_muldiv ? md_result : x_csr ? csr_read : x_jal || x_jalr ? sequential_pc : alu_result;
    wire [31:0] x_nextpc = x_mret ? return_pc : taken ? target : sequential_pc;
    wire mem_misaligned = (x_load || x_store) &&
        ((x_insn[13:12]==1 && alu_result[0]) || (x_insn[13:12]==2 && alu_result[1:0]!=0));
    logic x_trap;
    logic [31:0] x_cause, x_tval;
    always_comb begin
        x_trap=1; x_cause=0; x_tval=0;
        if (x_ifault) begin x_cause=1; x_tval=x_fault_addr; end
        else if (x_illegal || (x_csr && csr_illegal)) begin x_cause=2; x_tval=x_raw; end
        else if (x_ebreak) begin x_cause=3; x_tval=x_pc; end
        else if (x_ecall) begin x_cause=11; end
        else if (taken && target[0]) begin x_cause=0; x_tval=target; end
        else if (mem_misaligned) begin x_cause=x_store ? 32'd6 : 32'd4; x_tval=alu_result; end
        else x_trap=0;
    end
    wire load_hazard = m_valid && m_load && m_write &&
                       (x_mem_hit1 || x_mem_hit2);
    wire serial_wait = ((x_csr || x_mret || x_muldiv) && (m_valid || w_valid)) || (x_muldiv && !md_ready);
    wire x_ready = !x_valid || (m_ready && !load_hazard && !serial_wait);
    wire x_fire = x_valid && m_ready && !load_hazard && !serial_wait && !trap_fire;
    rv32_muldiv muldiv_unit (
        .clk(clk),.reset(reset || trap_fire),
        .start(x_valid && x_muldiv && !m_valid && !w_valid),.consume(x_fire && x_muldiv),
        .operation(x_insn[14:12]),.a(x_src1),.b(x_src2),.ready(md_ready),.result(md_result)
    );
    wire x_redirect = x_fire && !x_trap && (taken || x_fencei || x_mret);
    assign redirect = trap_fire || irq_fire || x_redirect;
    assign redirect_pc = trap_fire ? vector_base : irq_fire ? interrupt_vector : x_nextpc;
    assign f_ready = x_ready && !redirect && !reset && !irq_pending &&
                     !(x_valid && (x_csr || x_mret)) && !(m_valid && (m_csr || m_mret));
    logic [3:0] access_mask;
    always_comb begin
        case (x_insn[13:12])
            0: access_mask=4'b0001 << alu_result[1:0];
            1: access_mask=4'b0011 << alu_result[1:0];
            default: access_mask=4'b1111;
        endcase
    end

    assign trace_valid = w_valid && !reset;
    assign trace_rd = w_write && !w_trap ? w_rd : 5'b0;
    assign trace_rd_data = trace_rd==0 ? 32'b0 : w_result;
    assign trace_trap = w_trap;
    always_ff @(posedge clk) begin
        if (reset) begin
            x_valid<=0; m_valid<=0; w_valid<=0; m_sent<=0;
            m_forward<=0; w_write<=0;
            trace_order<=0;
            architectural_pc<=RESET_PC;
        end else begin
            if (w_valid) trace_order<=trace_order+1;
            w_valid<=m_fire || irq_fire;
            w_write<=0;
            if (m_fire) begin
                w_result<=m_value; w_rd<=m_rd; w_write<=m_write && !m_exception; w_trap<=m_exception;
                trace_pc<=m_pc; trace_insn<=m_raw;
                trace_next_pc<=m_exception ? vector_base : m_nextpc;
                architectural_pc<=m_exception ? vector_base : m_nextpc;
                trace_interrupt<=0;
                trace_rs1<=m_rs1; trace_rs2<=m_rs2;
                trace_rs1_data<=m_r1; trace_rs2_data<=m_r2;
                trace_cause<=m_exception ? m_final_cause : 32'b0;
                trace_tval<=m_exception ? m_final_tval : 32'b0;
                trace_mem_addr<={m_result[31:2],2'b0};
                trace_mem_rdata<=d_rsp_data; trace_mem_wdata<=m_wdata;
                trace_mem_rmask<=m_load && !m_exception ? m_mask : 4'b0;
                trace_mem_wmask<=m_store && !m_exception ? m_mask : 4'b0;
            end else if (irq_fire) begin
                w_result<=0; w_rd<=0; w_write<=0; w_trap<=1;
                trace_pc<=architectural_pc; trace_next_pc<=interrupt_vector; trace_insn<=0;
                trace_rs1<=0; trace_rs2<=0; trace_rs1_data<=0; trace_rs2_data<=0;
                trace_cause<=irq_cause; trace_tval<=0; trace_interrupt<=1;
                trace_mem_rmask<=0; trace_mem_wmask<=0;
                architectural_pc<=interrupt_vector;
            end
            if (m_ready) begin
                m_valid<=x_fire;
                m_forward<=0;
                m_sent<=0;
                if (x_fire) begin
                    m_pc<=x_pc; m_insn<=x_insn; m_raw<=x_raw; m_nextpc<=x_nextpc; m_result<=x_result;
                    m_rs1<=x_rs1; m_rs2<=x_rs2; m_rd<=x_rd; m_write<=x_write && !x_trap;
                    m_forward<=x_write && !x_trap && !x_load;
                    m_r1<=x_src1; m_r2<=x_src2;
                    m_load<=x_load; m_store<=x_store; m_trap<=x_trap;
                    m_cause<=x_cause; m_tval<=x_tval;
                    m_wdata<=x_src2 << {alu_result[1:0],3'b0}; m_mask<=access_mask;
                    m_csr<=x_csr; m_mret<=x_mret; m_csr_write<=csr_write; m_csr_data<=csr_new;
                end
            end else if (d_req_valid && d_req_ready) m_sent<=1;
            if (redirect) x_valid<=0;
            else if (x_ready) begin
                x_valid<=f_valid && f_ready;
                if (f_valid && f_ready) begin
                    x_pc<=f_pc; x_insn<=f_insn; x_raw<=f_raw; x_short<=f_short;
                    x_ifault<=f_error; x_fault_addr<=f_fault_addr;
                    x_rs1<=dec_rs1; x_rs2<=dec_rs2; x_rd<=dec_rd;
                    x_mem_hit1<=dec_rs1==x_rd; x_mem_hit2<=dec_rs2==x_rd;
                    x_wb_hit1<=dec_rs1==m_rd; x_wb_hit2<=dec_rs2==m_rd;
                    x_r1<=wb_forward && dec_rs1==w_rd ? w_result : rf_r1;
                    x_r2<=wb_forward && dec_rs2==w_rd ? w_result : rf_r2;
                    x_imm<=dec_imm; x_aluop<=dec_alu; x_asel<=dec_asel; x_bimm<=dec_bimm;
                    // Carry the architectural write qualification through the
                    // pipeline so bypass control never waits on an rd!=0 tree.
                    x_write<=dec_write && dec_rd!=0; x_branch<=dec_branch; x_jal<=dec_jal; x_jalr<=dec_jalr;
                    x_load<=dec_load; x_store<=dec_store; x_fencei<=dec_fencei;
                    x_ecall<=dec_ecall; x_ebreak<=dec_ebreak;
                    x_illegal<=dec_illegal || f_illegal;
                    x_csr<=dec_csr; x_mret<=dec_mret; x_muldiv<=dec_muldiv;
                end
            end else if (x_valid) begin
                // Retain bypassed values when their producer leaves WB during a stall.
                x_r1<=x_src1; x_r2<=x_src2;
                x_wb_hit1<=x_mem_hit1; x_wb_hit2<=x_mem_hit2;
            end
        end
    end
    // Decoder source-use flags determine zero register indices; FENCE needs no
    // additional action because all memory operations complete in program order.
    wire unused_decode = &{1'b0,dec_use1,dec_use2,dec_fence,dec_wfi,trap_vector[1],word_pc,m_insn[19:15],m_insn[11:0]};
endmodule
