// Separate arithmetic engines, sharing the core's single outstanding M slot.
module rv32_muldiv (
    input logic clk,reset,start,consume,
    input logic [2:0] operation,
    input logic [31:0] a,b,
    output logic ready,
    output logic [31:0] result
);
    logic [2:0] op;
    wire multiply_ready,divide_ready;
    wire [63:0] product;
    wire [31:0] division;
    always_ff @(posedge clk)begin
        if(reset)op<=0;
        else if(start)op<=operation;
    end
    rv32_booth_wallace multiplier (
        .clk(clk),.reset(reset),.start(start&&!operation[2]),.consume(consume&&!op[2]),
        .a(a),.b(b),.signed_a(operation==1||operation==2),.signed_b(operation==1),
        .ready(multiply_ready),.result(product)
    );
    rv32_srt4 divider (
        .clk(clk),.reset(reset),.start(start&&operation[2]),.consume(consume&&op[2]),
        .a(a),.b(b),.is_signed(!operation[0]),.want_remainder(operation[1]),
        .ready(divide_ready),.result(division)
    );
    assign ready=op[2] ? divide_ready : multiply_ready;
    assign result=op[2] ? division : op==0 ? product[31:0] : product[63:32];
endmodule
