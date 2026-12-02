// Check instruction-access faults at every RVFI packet, not only the stock
// scheduled check cycle. This observes actual adapter outputs.
    always @(posedge clk)if(!reset && rvfi_valid && instruction_fault)begin
        assert(rvfi_trap);
        assert(rvfi_mem_fault);
        assert(rvfi_insn==0);
    end
