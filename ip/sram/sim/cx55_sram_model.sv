// Simulation only. Unknown initial memory; writes modify enabled bits only.
// Validated at wrapper outputs against the unmodified compiler behavioral model.
module cx55_sram_model #(
    parameter integer WORDS = 512,
    parameter integer AW = $clog2(WORDS)
) (
    input wire CLK,
    input wire [AW-1:0] A,
    input wire [31:0] D,
    input wire CEB,
    input wire GWEB,
    input wire [31:0] WEB,
    output reg [31:0] Q
);
    reg [31:0] storage [0:WORDS-1];
    always @(posedge CLK) begin
        if (!CEB) begin
            if (!GWEB) begin
                for (integer bitnum=0; bitnum<32; bitnum=bitnum+1)
                    if (!WEB[bitnum]) begin
                        storage[A][bitnum] <= D[bitnum];
                        Q[bitnum] <= D[bitnum];
                    end
            end else Q <= storage[A];
        end
    end
endmodule
