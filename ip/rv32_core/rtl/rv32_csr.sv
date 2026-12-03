// M-only CSR bank. Only implemented ISA extensions are advertised in misa.
module rv32_csr (
    input logic clk, reset,
    input logic [11:0] read_addr,
    input logic access_write,
    output logic [31:0] read_data,
    output logic illegal,
    input logic write_enable,
    input logic [11:0] write_addr,
    input logic [31:0] write_data,
    input logic retired,
    input logic trap_enter,
    input logic [31:0] trap_pc, trap_cause, trap_value,
    input logic return_enter,
    input logic irq_external, irq_timer, irq_software,
    output logic irq_pending,
    output logic [31:0] irq_cause,
    output logic [31:0] trap_vector, return_pc
);
    logic mstatus_mie, mstatus_mpie;
    logic [31:0] mie, mtvec, mepc, mcause, mtval, mscratch;
    logic [63:0] mcycle, minstret;
    logic inhibit_cycle, inhibit_instret;
    wire [31:0] mip = {20'b0,irq_external,3'b0,irq_timer,3'b0,irq_software,3'b0};
    wire [31:0] enabled = mie & mip;
    assign irq_pending = mstatus_mie && (|enabled);
    assign irq_cause = enabled[11] ? 32'h8000000b : enabled[3] ? 32'h80000003 : 32'h80000007;
    assign trap_vector = mtvec;
    assign return_pc = mepc;
    rv32_counter64 cycle_counter (
        .clk, .reset, .increment(!inhibit_cycle),
        .write_enable(write_enable && (write_addr==12'hb00 || write_addr==12'hb80)),
        .write_high(write_addr[7]), .write_data, .value(mcycle)
    );
    rv32_counter64 retired_counter (
        .clk, .reset, .increment(retired && !inhibit_instret),
        .write_enable(write_enable && (write_addr==12'hb02 || write_addr==12'hb82)),
        .write_high(write_addr[7]), .write_data, .value(minstret)
    );
    wire unused_alignment = &{1'b0,trap_pc[0]};
    always_comb begin
        illegal=0;
        case (read_addr)
            12'h300: read_data={19'b0,2'b11,3'b0,mstatus_mpie,3'b0,mstatus_mie,3'b0};
            12'h301: read_data=32'h40001104;
            12'h304: read_data=mie;
            12'h305: read_data=mtvec;
            // Privileged ISA 1.12 section 3.1.11: no mcounteren without U-mode.
            // Address 0x306 follows the unimplemented-CSR illegal-access path.
            12'h310: read_data=0;
            12'h320: read_data={29'b0,inhibit_instret,1'b0,inhibit_cycle};
            12'h340: read_data=mscratch;
            12'h341: read_data=mepc;
            12'h342: read_data=mcause;
            12'h343: read_data=mtval;
            12'h344: read_data=mip;
            12'hb00: read_data=mcycle[31:0];
            12'hb80: read_data=mcycle[63:32];
            12'hb02: read_data=minstret[31:0];
            12'hb82: read_data=minstret[63:32];
            12'hf11,12'hf12,12'hf14,12'hf15: read_data=0;
            12'hf13: read_data=1;
            default: begin
                read_data=0;
                // Unimplemented machine HPM counters/event selectors are legal
                // read-as-zero, write-ignored CSRs. User aliases are not exposed.
                illegal=!((read_addr>=12'h323 && read_addr<=12'h33f) ||
                          (read_addr>=12'hb03 && read_addr<=12'hb1f) ||
                          (read_addr>=12'hb83 && read_addr<=12'hb9f));
            end
        endcase
        if (read_addr[11:10]==2'b11 && access_write) illegal=1;
    end
    always_ff @(posedge clk) begin
        if (reset) begin
            mstatus_mie<=0; mstatus_mpie<=0;
            mie<=0; mtvec<=0; mepc<=0; mcause<=0; mtval<=0; mscratch<=0;
            inhibit_cycle<=0; inhibit_instret<=0;
        end else begin
            if (write_enable) begin
                case (write_addr)
                    12'h300: begin mstatus_mie<=write_data[3]; mstatus_mpie<=write_data[7]; end
                    12'h304: mie<=write_data & 32'h888;
                    12'h305: mtvec<={write_data[31:2],1'b0,write_data[1:0]==1};
                    12'h320: begin inhibit_cycle<=write_data[0]; inhibit_instret<=write_data[2]; end
                    12'h340: mscratch<=write_data;
                    12'h341: mepc<={write_data[31:1],1'b0};
                    12'h342: mcause<=write_data;
                    12'h343: mtval<=write_data;
                    default: ; // Architecturally read-only fields in writable CSRs are WARL.
                endcase
            end
            if (trap_enter) begin
                mepc<={trap_pc[31:1],1'b0}; mcause<=trap_cause; mtval<=trap_value;
                mstatus_mpie<=mstatus_mie; mstatus_mie<=0;
            end else if (return_enter) begin
                mstatus_mie<=mstatus_mpie; mstatus_mpie<=1;
            end
        end
    end
endmodule
