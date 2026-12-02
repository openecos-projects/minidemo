// Instruction semantics use pinned riscv-formal with audited DIV/REM signed
// expression fixes in generated copies (models.py); original files unchanged.
// System instructions are additionally checked by the independent Spike run.
module rv32_rvfi_check (
    input logic clk,reset,
    input logic rvfi_valid,
    input logic [63:0] rvfi_order,
    input logic [31:0] rvfi_insn,
    input logic rvfi_trap,rvfi_halt,rvfi_intr,
    input logic [1:0] rvfi_mode,rvfi_ixl,
    input logic [4:0] rvfi_rs1_addr,rvfi_rs2_addr,rvfi_rd_addr,
    input logic [31:0] rvfi_rs1_rdata,rvfi_rs2_rdata,rvfi_rd_wdata,
    input logic [31:0] rvfi_pc_rdata,rvfi_pc_wdata,
    input logic [31:0] rvfi_mem_addr,rvfi_mem_rdata,rvfi_mem_wdata,
    input logic [3:0] rvfi_mem_rmask,rvfi_mem_wmask,
    input logic rvfi_mem_fault,
    input logic [3:0] rvfi_mem_fault_rmask,rvfi_mem_fault_wmask
);
    wire spec_valid,spec_trap;
    wire [4:0] spec_rs1_addr,spec_rs2_addr,spec_rd_addr;
    wire [31:0] spec_rd_wdata,spec_pc_wdata,spec_mem_addr,spec_mem_wdata;
    wire [3:0] spec_mem_rmask,spec_mem_wmask;
    rvfi_isa_rv32imc spec(.*);
    reg [63:0] next_order;
    reg seen,previous_trap;
    reg [31:0] next_pc;
    // Precise register state is checked across *all* instruction packets,
    // including CSR/return/system instructions absent from the ISA model set.
    reg [31:0] shadow[32];
    reg [31:0] known;
    wire system_insn=rvfi_insn[1:0]==3 && (rvfi_insn[6:0]==7'h73 || rvfi_insn[6:0]==7'h0f);
    integer lane;
    always @(posedge clk)begin
        if(reset)begin next_order<=0;seen<=0;previous_trap<=0;next_pc<=0;known<=1;end
        else if(rvfi_valid)begin
            assert(rvfi_order==next_order);
            next_order<=next_order+1;
            assert(!rvfi_halt && rvfi_mode==3 && rvfi_ixl==1);
            assert(!rvfi_pc_rdata[0]);
            if(rvfi_insn[1:0]!=3)assert(rvfi_insn[31:16]==0);
            if(seen && !rvfi_intr && !previous_trap)assert(rvfi_pc_rdata==next_pc);
            if(previous_trap)assert(rvfi_intr);
            seen<=1;previous_trap<=rvfi_trap;next_pc<=rvfi_pc_wdata;
            if(rvfi_rs1_addr==0)begin assert(rvfi_rs1_rdata==0);end
            else begin
                if(known[rvfi_rs1_addr])assert(rvfi_rs1_rdata==shadow[rvfi_rs1_addr]);
                known[rvfi_rs1_addr]<=1;shadow[rvfi_rs1_addr]<=rvfi_rs1_rdata;
            end
            if(rvfi_rs2_addr==0)begin assert(rvfi_rs2_rdata==0);end
            else begin
                if(known[rvfi_rs2_addr])assert(rvfi_rs2_rdata==shadow[rvfi_rs2_addr]);
                known[rvfi_rs2_addr]<=1;shadow[rvfi_rs2_addr]<=rvfi_rs2_rdata;
            end
            if(rvfi_rs1_addr==rvfi_rs2_addr)assert(rvfi_rs1_rdata==rvfi_rs2_rdata);
            if(rvfi_rd_addr==0)begin assert(rvfi_rd_wdata==0);end
            else begin known[rvfi_rd_addr]<=1;shadow[rvfi_rd_addr]<=rvfi_rd_wdata;end
            if(rvfi_trap)assert(rvfi_rd_addr==0 && rvfi_mem_rmask==0 && rvfi_mem_wmask==0);
            if(|(rvfi_mem_rmask | rvfi_mem_wmask | rvfi_mem_fault_rmask | rvfi_mem_fault_wmask))
                assert(rvfi_mem_addr[1:0]==0);
            if(rvfi_mem_fault)begin
                assert(rvfi_trap);
                if(rvfi_insn==0)assert(rvfi_mem_fault_rmask==0 && rvfi_mem_fault_wmask==0);
            end else assert(rvfi_mem_fault_rmask==0 && rvfi_mem_fault_wmask==0);
            // No unrecognized instruction silently escapes verification.
            if(!spec_valid && !system_insn)assert(rvfi_trap);
            if(spec_valid)begin
                if(rvfi_mem_fault)begin
                    assert(|(spec_mem_rmask | spec_mem_wmask));
                    assert(rvfi_mem_addr==spec_mem_addr);
                    assert(rvfi_mem_fault_rmask==spec_mem_rmask);
                    assert(rvfi_mem_fault_wmask==spec_mem_wmask);
                end else begin
                    assert(rvfi_trap==spec_trap);
                    if(!spec_trap)begin
                        if(spec_rs1_addr!=0)assert(rvfi_rs1_addr==spec_rs1_addr);
                        if(spec_rs2_addr!=0)assert(rvfi_rs2_addr==spec_rs2_addr);
                        assert(rvfi_rd_addr==spec_rd_addr && rvfi_rd_wdata==spec_rd_wdata)
                            else $error("RVFI register mismatch pc=%h insn=%h rs1=%h rs2=%h rd=%d/%d data=%h/%h",
                                rvfi_pc_rdata,rvfi_insn,rvfi_rs1_rdata,rvfi_rs2_rdata,
                                rvfi_rd_addr,spec_rd_addr,rvfi_rd_wdata,spec_rd_wdata);
                        assert(rvfi_pc_wdata==spec_pc_wdata);
                        assert(rvfi_mem_rmask==spec_mem_rmask && rvfi_mem_wmask==spec_mem_wmask);
                        if(|(spec_mem_rmask | spec_mem_wmask))assert(rvfi_mem_addr==spec_mem_addr);
                        for(lane=0;lane<4;lane=lane+1)if(spec_mem_wmask[lane])
                            assert(rvfi_mem_wdata[8*lane+:8]==spec_mem_wdata[8*lane+:8]);
                    end
                end
            end
        end
    end
endmodule
