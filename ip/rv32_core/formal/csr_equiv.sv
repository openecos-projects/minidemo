module csr_equiv(input clk);
    (* anyseq *) reg reset,access_write,write_enable,retired,trap_enter,return_enter;
    (* anyseq *) reg irq_external,irq_timer,irq_software;
    (* anyseq *) reg [11:0] read_addr,write_addr;
    (* anyseq *) reg [31:0] write_data,trap_pc,trap_cause,trap_value;
    wire [323:0] state_a,state_b;
    wire [129:0] out_a,out_b;
    rv32_csr dut(.clk,.reset,.read_addr,.access_write,.write_enable,.write_addr,.write_data,
        .retired,.trap_enter,.trap_pc,.trap_cause,.trap_value,.return_enter,
        .irq_external,.irq_timer,.irq_software,.observe_state(state_a),
        .read_data(out_a[31:0]),.illegal(out_a[32]),.irq_pending(out_a[33]),
        .irq_cause(out_a[65:34]),.trap_vector(out_a[97:66]),.return_pc(out_a[129:98]));
    rv32_csr_reference reference(.clk,.reset,.read_addr,.access_write,.write_enable,.write_addr,.write_data,
        .retired,.trap_enter,.trap_pc,.trap_cause,.trap_value,.return_enter,
        .irq_external,.irq_timer,.irq_software,.observe_state(state_b),
        .read_data(out_b[31:0]),.illegal(out_b[32]),.irq_pending(out_b[33]),
        .irq_cause(out_b[65:34]),.trap_vector(out_b[97:66]),.return_pc(out_b[129:98]));
    reg initialized=0;
    always @(posedge clk)begin
        initialized<=1;
        if(!initialized)assume(reset);
        if(initialized)begin
            assert(state_a==state_b);
            assert(out_a==out_b);
            cover(write_enable && write_addr==12'hb02 && retired && !reset);
            cover(write_enable && write_addr==12'hb82 && retired && !reset);
            cover(trap_enter && return_enter && !reset);
            cover(out_a[33] && irq_external && irq_timer && irq_software && !reset);
            cover(access_write && out_a[32] && !reset);
        end
    end
endmodule
