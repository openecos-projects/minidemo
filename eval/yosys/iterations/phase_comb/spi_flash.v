// Compact APB-to-SPI flash reader for sequential instruction fetches.
// Uses N25Q Fast Read (0x0b) and keeps CS asserted across adjacent words.
// All state and IO timing remain synchronous to PCLK; SCK = PCLK / 2.
module spi_flash #(
    parameter logic [31:0] flash_addr_start = 32'h4000_0000,
    parameter logic [31:0] flash_addr_end   = 32'h407f_ffff,
    parameter integer spi_cs_num = 2
) (
    input  logic                         pclk,
    input  logic                         presetn,
    input  logic [31:0]                  paddr,
    input  logic                         psel,
    input  logic                         penable,
    input  logic                         pwrite,
    input  logic [31:0]                  pwdata,
    input  logic [3:0]                   pwstrb,
    output logic                         pready,
    output logic [31:0]                  prdata,
    output logic                         pslverr,
    output logic                         spi_clk,
    output logic [spi_cs_num-1:0]        spi_cs,
    output logic                         spi_mosi,
    input  logic                         spi_miso,
    output logic                         spi_irq_out
);

    typedef enum logic [2:0] {
        IDLE,
        BREAK_CS,
        START_COMMAND,
        SEND_COMMAND,
        SEND_DUMMY,
        READ_DATA,
        FINISH_WORD,
        RESPOND
    } state_t;

    state_t state;
    logic [31:0] command_shift;
    logic [31:0] receive_shift;
    logic [23:0] next_addr;
    logic [5:0] bit_count;
    logic [2:0] break_count;
    logic miso_sample;
    logic miso_sample_valid;
    logic stream_valid;
    logic response_valid;

    wire request = psel && penable && !pwrite;

    assign spi_mosi = state == SEND_COMMAND ? command_shift[31] : 1'b0;

    always_comb begin
        spi_cs = {spi_cs_num{1'b1}};
        if (state == START_COMMAND || state == SEND_COMMAND || state == SEND_DUMMY ||
            state == READ_DATA || state == FINISH_WORD ||
            state == RESPOND || (state == IDLE && stream_valid))
            spi_cs[0] = 1'b0;
    end

    always_comb begin
        pready = response_valid;
        pslverr = 1'b0;
        spi_irq_out = 1'b0;
        prdata = {
            receive_shift[7:0],
            receive_shift[15:8],
            receive_shift[23:16],
            receive_shift[31:24]
        };
    end

    always_ff @(posedge pclk or negedge presetn) begin
        if (!presetn) begin
            state          <= IDLE;
            command_shift  <= '0;
            receive_shift  <= '0;
            next_addr      <= '0;
            bit_count      <= '0;
            break_count    <= '0;
            miso_sample    <= 1'b1;
            miso_sample_valid <= 1'b0;
            stream_valid   <= 1'b0;
            response_valid <= 1'b0;
        end else begin
            response_valid <= 1'b0;
            case (state)
                IDLE: begin
                    if (request && !response_valid) begin
                        next_addr     <= paddr[23:0];
                        receive_shift <= '0;
                        bit_count     <= '0;
                        if (stream_valid && paddr[23:0] == next_addr) begin
                            // The flash has already advanced to this word.
                            state    <= READ_DATA;
                        end else begin
                            command_shift <= {8'h0b, paddr[23:0]};
                            stream_valid  <= 1'b0;
                            if (stream_valid) begin
                                // N25Q tSHSL is 20 ns; five PCLK cycles
                                // cover it through the 108 MHz fast-read limit.
                                break_count <= 5;
                                state <= BREAK_CS;
                            end else begin
                                state    <= START_COMMAND;
                            end
                        end
                    end
                end

                BREAK_CS: begin
                    if (break_count == 1) begin
                        state       <= START_COMMAND;
                        break_count <= '0;
                    end else begin
                        break_count <= break_count - 1'b1;
                    end
                end

                START_COMMAND: begin
                    // Give CS a PCLK edge of setup before the first SCK edge.
                    state <= SEND_COMMAND;
                end

                SEND_COMMAND: begin
                    if (spi_clk) begin
                        // The preceding SCK rising edge sampled this bit.
                        if (bit_count == 6'd31) begin
                            state     <= SEND_DUMMY;
                            bit_count <= '0;
                        end else begin
                            bit_count <= bit_count + 1'b1;
                            command_shift <= {command_shift[30:0], 1'b0};
                        end
                    end
                end

                SEND_DUMMY: begin
                    if (spi_clk) begin
                        if (bit_count == 6'd7) begin
                            state         <= READ_DATA;
                            bit_count     <= '0;
                            receive_shift <= '0;
                            miso_sample   <= 1'b1;
                            miso_sample_valid <= 1'b0;
                        end else begin
                            bit_count <= bit_count + 1'b1;
                        end
                    end
                end

                READ_DATA: begin
                    if (spi_clk) begin
                        if (miso_sample_valid)
                            receive_shift <= {receive_shift[30:0], miso_sample};
                        miso_sample   <= spi_miso;
                        miso_sample_valid <= 1'b1;
                        if (bit_count == 6'd31) begin
                            state <= FINISH_WORD;
                        end else begin
                            bit_count <= bit_count + 1'b1;
                        end
                    end
                end

                FINISH_WORD: begin
                    // Drain the final pipelined MISO sample.
                    receive_shift  <= {receive_shift[30:0], miso_sample};
                    next_addr      <= next_addr + 24'd4;
                    stream_valid   <= 1'b1;
                    response_valid <= 1'b1;
                    state          <= RESPOND;
                end

                RESPOND: begin
                    // Leave the stream open; adjacent APB reads need no header.
                    state <= IDLE;
                end

                default: begin
                    state   <= IDLE;
                end
            endcase
        end
    end

    // Shift SCK by half a PCLK relative to the PCLK-posedge data path. MOSI
    // then has 1.5 PCLK periods from launch to the next sampling edge.
    always_ff @(negedge pclk or negedge presetn) begin
        if (!presetn)
            spi_clk <= 1'b0;
        else if (state == SEND_COMMAND || state == SEND_DUMMY || state == READ_DATA)
            spi_clk <= ~spi_clk;
        else
            spi_clk <= 1'b0;
    end

endmodule
