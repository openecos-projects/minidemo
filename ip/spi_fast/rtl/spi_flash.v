// Compact APB-to-SPI flash reader for sequential instruction fetches.
// Uses N25Q Fast Read (0x0b) and keeps CS asserted across adjacent words.
// SCK/MOSI and raw MISO sampling use PCLK falling edges; control and data
// assembly use rising edges. SCK = PCLK / 2. No cache or derived-clock domain.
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
    logic cs_active;
    logic phase;

    // Capture an asynchronous reset pulse and release only after eight PCLK
    // rising edges. PCLK must keep running during reset. The serial pins are
    // stopped on clock edges below: an asynchronous reset must never truncate
    // an SCK high pulse or release CS immediately after SCK rises.
    // Eight cycles also guarantee >=20 ns CS-high recovery at PCLK<=216 MHz,
    // including a reset pulse shorter than one PCLK and an immediate APB read.
    (* async_reg = "true" *) logic [7:0] reset_pipe;
    wire reset_active = reset_pipe[7];
    always_ff @(posedge pclk or negedge presetn) begin
        if (!presetn)
            reset_pipe <= 8'hff;
        else
            reset_pipe <= {reset_pipe[6:0], 1'b0};
    end

    // APB address/control are already valid during SETUP. Launching then
    // overlaps that mandatory bus cycle with the serial transaction.
    wire request = psel && !pwrite;
    wire [31:0] received_word = {receive_shift[30:0], miso_sample};

    always_comb begin
        spi_cs = {spi_cs_num{1'b1}};
        spi_cs[0] = !cs_active;
    end

    always_comb begin
        pready = response_valid && !reset_active;
        pslverr = 1'b0;
        spi_irq_out = 1'b0;
        prdata = {
            receive_shift[7:0],
            receive_shift[15:8],
            receive_shift[23:16],
            receive_shift[31:24]
        };
    end

    always_ff @(posedge pclk) begin
        if (reset_active) begin
            state          <= IDLE;
            command_shift  <= '0;
            receive_shift  <= '0;
            next_addr      <= '0;
            bit_count      <= '0;
            break_count    <= '0;
            miso_sample_valid <= 1'b0;
            stream_valid   <= 1'b0;
            response_valid <= 1'b0;
            // SCK is forced low at a falling PCLK edge. Release CS at the
            // following rising edge, >=1.5 PCLK after the last SCK rise.
            if (!spi_clk)
                cs_active <= 1'b0;
            phase          <= 1'b1;
        end else begin
            // Predict the next falling-edge SCK value in this clock domain.
            // Using phase for the enables avoids a half-cycle feedback path
            // from the loaded SCK output flop into all receive/state flops.
            if (state == SEND_COMMAND || state == SEND_DUMMY || state == READ_DATA)
                phase <= ~phase;
            else
                phase <= 1'b1;
            response_valid <= 1'b0;
            case (state)
                IDLE: begin
                    if (request && !response_valid) begin
                        next_addr     <= paddr[23:0];
                        receive_shift <= '0;
                        miso_sample_valid <= 1'b0;
                        bit_count     <= '0;
                        if (stream_valid && paddr[23:0] == next_addr) begin
                            // The flash has already advanced to this word.
                            state    <= READ_DATA;
                        end else begin
                            command_shift <= {8'h0b, paddr[23:0]};
                            stream_valid  <= 1'b0;
                            if (stream_valid) begin
                                cs_active <= 1'b0;
                                // N25Q tSHSL is 20 ns; five PCLK cycles
                                // cover it through the 108 MHz fast-read limit.
                                break_count <= 5;
                                state <= BREAK_CS;
                            end else begin
                                cs_active <= 1'b1;
                                state    <= START_COMMAND;
                            end
                        end
                    end
                end

                BREAK_CS: begin
                    if (break_count == 1) begin
                        cs_active   <= 1'b1;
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
                    if (phase) begin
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
                    if (phase) begin
                        if (bit_count == 6'd7) begin
                            state         <= READ_DATA;
                            bit_count     <= '0;
                            receive_shift <= '0;
                            miso_sample_valid <= 1'b0;
                        end else begin
                            bit_count <= bit_count + 1'b1;
                        end
                    end
                end

                READ_DATA: begin
                    if (!phase && miso_sample_valid)
                        receive_shift <= received_word;
                    if (phase) begin
                        miso_sample_valid <= 1'b1;
                        if (bit_count == 6'd31) begin
                            // Capture the final bit at the following falling
                            // edge; RESPOND commits the complete word.
                            next_addr      <= next_addr + 24'd4;
                            stream_valid   <= 1'b1;
                            state          <= RESPOND;
                        end else begin
                            bit_count <= bit_count + 1'b1;
                        end
                    end
                end

                RESPOND: begin
                    receive_shift <= received_word;
                    response_valid <= 1'b1;
                    // Leave the stream open; adjacent APB reads need no header.
                    state <= IDLE;
                end

                default: begin
                    state   <= IDLE;
                end
            endcase
        end
    end

    // Sample every falling edge. Only samples taken two PCLK periods after
    // the preceding SCK fall are consumed (READ_DATA phase=0 or RESPOND).
    // The intervening sample is ignored, including when MISO is not valid.
    // MOSI changes on SCK falling with one PCLK period of setup and hold.
    always_ff @(negedge pclk) begin
        miso_sample <= spi_miso;
        if (reset_active) begin
            spi_clk <= 1'b0;
            spi_mosi <= 1'b0;
        end else begin
            if (state == SEND_COMMAND || state == SEND_DUMMY || state == READ_DATA)
                spi_clk <= phase;
            else
                spi_clk <= 1'b0;
            if (state == START_COMMAND || (state == SEND_COMMAND && !phase))
                spi_mosi <= command_shift[31];
        end
    end

`ifdef VERILATOR
    // This is also the invariant behind the phase-specific STA exceptions.
    always @(posedge pclk)
        if (reset_active) begin end
        else if (state == SEND_COMMAND || state == SEND_DUMMY || state == READ_DATA)
            assert (phase == spi_clk);
`endif

endmodule
