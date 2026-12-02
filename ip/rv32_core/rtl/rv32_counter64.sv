// CSR counter: writes replace one half and suppress the entire increment.
// Registered prefix carries keep late retirement enables out of a 64-bit adder.
module rv32_counter64 #(parameter CHUNK=8)(
    input logic clk,reset,increment,write_enable,write_high,
    input logic [31:0] write_data,
    output logic [63:0] value
);
    localparam PARTS=64/CHUNK;
    logic [PARTS-2:0] carry;
    wire [63:0] incremented;
    wire [63:0] written=write_high ? {write_data,value[31:0]} : {value[63:32],write_data};
    assign incremented[CHUNK-1:0]=value[CHUNK-1:0]+{{(CHUNK-1){1'b0}},1'b1};
    for(genvar part=1;part<PARTS;part=part+1)begin: segment
        assign incremented[part*CHUNK+:CHUNK]=value[part*CHUNK+:CHUNK]+{{(CHUNK-1){1'b0}},carry[part-1]};
        always_ff @(posedge clk)begin
            if(reset)carry[part-1]<=0;
            else if(write_enable)carry[part-1]<=&written[part*CHUNK-1:0];
            else if(increment)carry[part-1]<=(&value[part*CHUNK-1:1]) && !value[0];
        end
    end
    always_ff @(posedge clk)begin
        if(reset)value<=0;
        else if(write_enable)value<=written;
        else if(increment)value<=incremented;
    end
`ifdef FORMAL
    reg initialized=0;
    always @(posedge clk)initialized<=1;
    for(genvar part=1;part<PARTS;part=part+1)begin: invariant
        always @(posedge clk)if(initialized)assert(carry[part-1]==(&value[part*CHUNK-1:0]));
    end
`endif
endmodule
