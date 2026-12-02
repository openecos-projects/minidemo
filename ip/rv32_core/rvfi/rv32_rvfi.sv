// Observational RVFI adapter. Native IRQ trace packets are boundary events,
// not retired instructions. Synchronous traps remain instruction packets.
// Memory addresses/data/masks use RISCV_FORMAL_ALIGNED_MEM conventions.
module rv32_rvfi (
    input logic clk,reset,
    input logic trace_valid,trace_trap,trace_interrupt,
    input logic [31:0] trace_pc,trace_next_pc,trace_insn,trace_cause,
    input logic [4:0] trace_rs1,trace_rs2,trace_rd,
    input logic [31:0] trace_rs1_data,trace_rs2_data,trace_rd_data,
    input logic [31:0] trace_mem_addr,trace_mem_rdata,trace_mem_wdata,
    input logic [3:0] trace_mem_rmask,trace_mem_wmask,
    input logic d_req_valid,d_req_ready,
    input logic [3:0] d_req_rmask,d_req_wstrb,
    output wire rvfi_valid,
    output logic [63:0] rvfi_order,
    output wire [31:0] rvfi_insn,
    output wire rvfi_trap,rvfi_halt,rvfi_intr,
    output wire [1:0] rvfi_mode,rvfi_ixl,
    output wire [4:0] rvfi_rs1_addr,rvfi_rs2_addr,rvfi_rd_addr,
    output wire [31:0] rvfi_rs1_rdata,rvfi_rs2_rdata,rvfi_rd_wdata,
    output wire [31:0] rvfi_pc_rdata,rvfi_pc_wdata,
    output wire [31:0] rvfi_mem_addr,rvfi_mem_rdata,rvfi_mem_wdata,
    output wire [3:0] rvfi_mem_rmask,rvfi_mem_wmask,
    output wire rvfi_mem_fault,
    output wire [3:0] rvfi_mem_fault_rmask,rvfi_mem_fault_wmask
);
    logic handler_pending;
    logic [3:0] access_rmask,access_wmask;
    wire instruction_fault=trace_trap && trace_cause==1;
    wire data_fault=trace_trap && (trace_cause==5 || trace_cause==7);
    assign rvfi_valid=trace_valid && !trace_interrupt && !reset;
    assign rvfi_insn=instruction_fault ? 32'b0 : trace_insn;
    assign rvfi_trap=trace_trap;
    assign rvfi_halt=0;
    assign rvfi_intr=handler_pending;
    assign rvfi_mode=3;
    assign rvfi_ixl=1;
    assign rvfi_rs1_addr=trace_rs1;
    assign rvfi_rs2_addr=trace_rs2;
    assign rvfi_rd_addr=trace_rd;
    assign rvfi_rs1_rdata=trace_rs1_data;
    assign rvfi_rs2_rdata=trace_rs2_data;
    assign rvfi_rd_wdata=trace_rd_data;
    assign rvfi_pc_rdata=trace_pc;
    assign rvfi_pc_wdata=trace_next_pc;
    assign rvfi_mem_addr=trace_mem_addr;
    assign rvfi_mem_rdata=trace_mem_rdata;
    assign rvfi_mem_wdata=trace_mem_wdata;
    assign rvfi_mem_rmask=trace_mem_rmask;
    assign rvfi_mem_wmask=trace_mem_wmask;
    assign rvfi_mem_fault=instruction_fault || data_fault;
    assign rvfi_mem_fault_rmask=data_fault ? access_rmask : 4'b0;
    assign rvfi_mem_fault_wmask=data_fault ? access_wmask : 4'b0;
    always @(posedge clk) begin
        if(reset)begin
            rvfi_order<=0;handler_pending<=0;access_rmask<=0;access_wmask<=0;
        end else begin
            if(d_req_valid && d_req_ready)begin access_rmask<=d_req_rmask;access_wmask<=d_req_wstrb;end
            if(rvfi_valid)begin rvfi_order<=rvfi_order+1;handler_pending<=trace_trap;end
            if(trace_valid && trace_interrupt)handler_pending<=1;
        end
    end
endmodule
