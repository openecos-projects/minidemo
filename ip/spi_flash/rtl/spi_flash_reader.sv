// Compact APB-to-SPI flash reader for sequential instruction fetches.
// Configurable read command and CS-retained sequential words.
// SCK/MOSI use PCLK falling edges; state and delayed MISO capture use rising
// edges. SCK = PCLK / (2*(divider+1)). No internal derived clock domain.
module spi_flash_reader (
    input logic pclk, reset_active,
    input logic [31:0] address,
    input logic request, flush,
    input logic [7:0] opcode, dummy_cycles, divider, cs_high_cycles,
    input logic [1:0] mode,
    input logic address_32bit, stream_enable,
    output logic ready,
    output logic [31:0] data,
    output logic idle, cs_n, sck, mosi,
    input logic miso
);

    typedef enum logic [2:0] {
        IDLE,
        BREAK_CS,
        START_COMMAND,
        SEND_COMMAND,
        SEND_DUMMY,
        READ_DATA,
        RESPOND,
        RESUME_READ
    } state_t;

    state_t state;
    logic [39:0] command_shift;
    logic [29:0] receive_shift;
    logic [31:0] next_addr;
    logic [7:0] bit_count;
    logic [7:0] break_count;
    logic [7:0] half_count;
    wire advance = half_count == 0;
    logic miso_sample;
    logic miso_sample_valid;
    logic stream_valid;
    logic response_valid;
    logic cs_active;
    logic phase;
    logic edge_seen;
    wire sample_phase=~(mode[1]^mode[0]);
    wire tx_phase=mode[1]^mode[0];

    assign idle = state == IDLE;
    assign cs_n = !cs_active;
    assign ready = response_valid && !reset_active;

    always_ff @(posedge pclk) begin
        if (reset_active) begin
            state          <= IDLE;
            command_shift  <= '0;
            receive_shift  <= '0;
            next_addr      <= '0;
            bit_count      <= '0;
            break_count    <= '0;
            miso_sample    <= 1'b1;
            data           <= 32'b0;
            miso_sample_valid <= 1'b0;
            stream_valid   <= 1'b0;
            response_valid <= 1'b0;
            // SCK is forced low at a falling PCLK edge. Release CS at the
            // following rising edge, >=1.5 PCLK after the last SCK rise.
            if (!sck)
                cs_active <= 1'b0;
            phase          <= mode[1];
            edge_seen      <= 1'b0;
            half_count     <= divider;
        end else begin
            // Predict the next falling-edge SCK value in this clock domain.
            // Using phase for the enables avoids a half-cycle feedback path
            // from the loaded SCK output flop into all receive/state flops.
            if (state == SEND_COMMAND || state == SEND_DUMMY || state == READ_DATA || state == RESUME_READ) begin
                if (advance) begin
                    phase <= ~phase;
                    half_count <= divider;
                    edge_seen <= 1'b1;
                end else half_count <= half_count - 1'b1;
            end else begin
                phase <= mode[1];
                edge_seen <= 1'b0;
                half_count <= divider;
            end
            response_valid <= 1'b0;
            case (state)
                IDLE: begin
                    if (flush) begin
                        cs_active <= 1'b0;
                        stream_valid <= 1'b0;
                    end else if (request && !response_valid) begin
                        next_addr     <= address;
                        receive_shift <= '0;
                        miso_sample_valid <= 1'b0;
                        bit_count     <= '0;
                        if (stream_enable && stream_valid && address == next_addr) begin
                            // The flash has already advanced to this word.
                            if(divider==0) state<=READ_DATA;
                            else begin
                                state<=RESUME_READ;
                                phase<=mode[1];
                                edge_seen<=1'b0;
                                half_count<=divider;
                            end
                        end else begin
                            command_shift <= address_32bit ? {opcode, address} : {opcode, address[23:0], 8'b0};
                            stream_valid  <= 1'b0;
                            if (stream_valid) begin
                                cs_active <= 1'b0;
                                // N25Q tSHSL is 20 ns; five PCLK cycles
                                // cover it through the 108 MHz fast-read limit.
                                break_count <= cs_high_cycles;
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

                RESUME_READ: if(advance) state<=READ_DATA;

                START_COMMAND: begin
                    // Give CS a PCLK edge of setup before the first SCK edge.
                    state <= SEND_COMMAND;
                end

                SEND_COMMAND: begin
                    if ((phase==sample_phase) && advance && (phase!=mode[1] || edge_seen)) begin
                        // The preceding SCK sampling edge consumed this bit.
                        if (bit_count == (address_32bit ? 8'd39 : 8'd31)) begin
                            if(dummy_cycles==0) state<=READ_DATA;
                            else state<=SEND_DUMMY;
                            bit_count <= '0;
                        end else begin
                            bit_count <= bit_count + 1'b1;
                            command_shift <= {command_shift[38:0], 1'b0};
                        end
                    end
                end

                SEND_DUMMY: begin
                    if ((phase==sample_phase) && advance && (phase!=mode[1] || edge_seen)) begin
                        if (bit_count == dummy_cycles - 1'b1) begin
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
                    if ((phase==sample_phase) && advance && (phase!=mode[1] || edge_seen)) begin
                        if (miso_sample_valid)
                            receive_shift <= {receive_shift[28:0], miso_sample};
                        miso_sample   <= miso;
                        miso_sample_valid <= 1'b1;
                        if (bit_count == 8'd31) begin
                            // The last bit is in miso_sample; concatenate it
                            // directly instead of spending a drain cycle.
                            data <= {receive_shift[5:0],miso_sample,miso,
                                     receive_shift[13:6],receive_shift[21:14],receive_shift[29:22]};
                            next_addr <= address_32bit ? next_addr + 32'd4 : {8'b0, next_addr[23:0] + 24'd4};
                            stream_valid   <= 1'b1;
                            response_valid <= 1'b1;
                            state          <= RESPOND;
                        end else begin
                            bit_count <= bit_count + 1'b1;
                        end
                    end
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

    // In default mode0/DIV0, MISO capture is 1.5 PCLK after SCK falling.
    // MOSI uses the configured launch phase; the sample phase is opposite.
    always_ff @(negedge pclk) begin
        if (reset_active) begin
            sck <= 1'b0;
            mosi <= 1'b0;
        end else begin
            if (state == SEND_COMMAND || state == SEND_DUMMY || state == READ_DATA || state == RESUME_READ)
                sck <= phase;
            else
                sck <= mode[1];
            if (state == START_COMMAND || (state == SEND_COMMAND && (phase==tx_phase)))
                mosi <= command_shift[39];
        end
    end

`ifdef VERILATOR
    // Phase prediction invariant; core screening uses no multicycle exception.
    always @(posedge pclk)
        if (reset_active) begin end
        else if (state == SEND_COMMAND || state == SEND_DUMMY || state == READ_DATA || state == RESUME_READ)
            assert (phase == sck);
`endif

endmodule
