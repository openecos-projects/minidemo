// Two-word assembly queue. Supports 16-bit instructions and cross-word 32-bit instructions.
module rv32_align #(
    parameter logic [31:0] RESET_PC=32'h30000000
) (
    input logic clk,reset,redirect,
    input logic [31:0] redirect_pc,
    input logic word_valid,
    output logic word_ready,
    input logic [31:0] word_data,
    input logic word_error,
    output logic inst_valid,
    input logic inst_ready,
    output logic [31:0] inst_pc,inst_raw,inst_expanded,inst_fault_addr,
    output logic inst_short,inst_error,inst_illegal
);
    logic [31:0] words[2];
    logic errors[2];
    logic [1:0] count;
    logic [31:0] pc;
    wire [15:0] first_half=pc[1] ? words[0][31:16] : words[0][15:0];
    wire compressed=first_half[1:0]!=3;
    wire crossing=pc[1] && !compressed;
    wire [31:0] expanded;
    wire illegal;
    rv32_decompress decompress(.c(first_half),.expanded(expanded),.illegal(illegal));
    assign inst_valid=!reset && count!=0 && (errors[0] || !crossing || count==2);
    assign inst_short=compressed;
    assign inst_raw=compressed ? {16'b0,first_half} : pc[1] ? {words[1][15:0],first_half} : words[0];
    assign inst_expanded=compressed ? expanded : inst_raw;
    assign inst_pc=pc;
    assign inst_error=errors[0] || (crossing && errors[1]);
    assign inst_fault_addr=errors[0] ? pc : pc+2;
    assign inst_illegal=compressed && illegal;
    wire consume=inst_valid && inst_ready;
    wire pop=consume && (pc[1] || !compressed);
    assign word_ready=!reset && !redirect && (count!=2 || pop);
    wire push=word_valid && word_ready;
    always_ff @(posedge clk) begin
        if(reset)begin count<=0;pc<=RESET_PC;end
        else if(redirect)begin count<=0;pc<=redirect_pc;end
        else begin
            if(consume)pc<=pc+(compressed ? 32'd2 : 32'd4);
            case({push,pop})
                2'b10:count<=count+1'b1;
                2'b01:count<=count-1'b1;
                default:;
            endcase
            if(pop)begin words[0]<=words[1];errors[0]<=errors[1];end
            if(push)begin words[1'(count-{1'b0,pop})]<=word_data;errors[1'(count-{1'b0,pop})]<=word_error;end
        end
    end
endmodule
