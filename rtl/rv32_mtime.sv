// Free-running machine time. Software writes override their half after the
// increment; the other half still observes the original 64-bit carry.
module rv32_mtime #(parameter CHUNK=8)(
    input logic clk,reset,write_low,write_high,
    input logic [31:0] write_data,
    output logic [63:0] value
);
    localparam PARTS=64/CHUNK;
    logic [PARTS-2:0] carry;
    wire [63:0] incremented;
    wire [63:0] updated={write_high ? write_data : incremented[63:32],
                        write_low ? write_data : incremented[31:0]};
    assign incremented[CHUNK-1:0]=value[CHUNK-1:0]+{{(CHUNK-1){1'b0}},1'b1};
    for(genvar part=1;part<PARTS;part=part+1)begin: segment
        assign incremented[part*CHUNK+:CHUNK]=value[part*CHUNK+:CHUNK]+{{(CHUNK-1){1'b0}},carry[part-1]};
        always_ff @(posedge clk)begin
            if(reset)carry[part-1]<=0;
            else carry[part-1]<=&updated[part*CHUNK-1:0];
        end
    end
    always_ff @(posedge clk)begin
        if(reset)value<=0;
        else value<=updated;
    end
`ifdef FORMAL
    reg initialized=0;
    always @(posedge clk)initialized<=1;
    for(genvar part=1;part<PARTS;part=part+1)begin: invariant
        always @(posedge clk)if(initialized)assert(carry[part-1]==(&value[part*CHUNK-1:0]));
    end
`endif
endmodule
