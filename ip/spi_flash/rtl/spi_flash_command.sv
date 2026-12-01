// Full-duplex, software-chunked single-lane SPI engine. PCLK is never gated.
module spi_flash_command #(
    parameter integer CS_COUNT = 2
) (
    input logic pclk, reset_active, reset_force, start, release_cs,
    input logic [127:0] tx_data,
    input logic first_mosi,
    input logic [6:0] first_index,
    input logic [7:0] bit_length, divider,
    input logic [1:0] mode,
    input logic lsb_first, keep_cs, auto_cs,
    input logic edge_override, cpol_cfg, tx_negedge_cfg, rx_negedge_cfg,
    input logic [CS_COUNT-1:0] select_mask,
    input logic miso,
    output logic [127:0] rx_data,
    output logic busy, done, held, sck, mosi,
    output logic [CS_COUNT-1:0] cs_n
);
    localparam [2:0] IDLE=0, SETUP=1, SHIFT=2, FINISH=3, HELD=4;
    logic [2:0] state;
    logic [8:0] ticks;
    logic [7:0] div_latched, bits_left;
    logic tx_negedge, rx_negedge, lsb, hold_end, auto_select;
    logic [127:0] tx_latched;
    logic [6:0] tx_index;
    logic sample, rx_clear;
    logic abort_pending;
    logic [7:0] rx_count;
    logic tx_started;
    logic [8:0] edges_left;
    wire rx_transition=(sck && rx_negedge) || (!sck && !rx_negedge);
    wire tx_transition=(sck && tx_negedge) || (!sck && !tx_negedge);

    assign busy = state==SETUP || state==SHIFT || state==FINISH;
    assign held = state==HELD;

    // Sample half a PCLK after the actual SPI sampling edge. This keeps the
    // output-clock load outside the control loop and adds MISO input margin.
    always_ff @(posedge pclk) begin
        if (reset_active || reset_force || abort_pending || rx_clear) begin
            rx_data <= 0;
            rx_count <= 0;
        end else if (sample) begin
            if (lsb) rx_data[rx_count[6:0]] <= miso;
            else rx_data <= {rx_data[126:0],miso};
            rx_count <= rx_count + 1'b1;
        end
    end

    always_ff @(negedge pclk) begin
        done <= 0;
        sample <= 0;
        rx_clear <= 0;
        if (reset_active) abort_pending<=1;
        if (reset_force) begin
            sck<=0;mosi<=0;cs_n<='1;state<=IDLE;
            ticks<=0;div_latched<=0;bits_left<=0;tx_latched<=0;tx_index<=0;
            tx_started<=0;tx_negedge<=1;rx_negedge<=0;lsb<=0;hold_end<=0;auto_select<=1;
            edges_left<=0;abort_pending<=0;rx_clear<=1;
        end else if (reset_active || abort_pending) begin
            // Complete a high pulse at the programmed rate before releasing
            // the pins. Do not asynchronously truncate SCK on a short reset.
            case (sck)
                1'b1: if (ticks!=0) ticks<=ticks-1'b1;
                      else begin sck<=0; ticks<=0; end
                default: begin
                    sck<=0; mosi<=0; cs_n<='1; state<=IDLE;
                    ticks<=0; div_latched<=0; bits_left<=0; tx_latched<=0;tx_index<=0;
                    tx_started<=0;
                    tx_negedge<=1; rx_negedge<=0; lsb<=0; hold_end<=0; auto_select<=1;
                    abort_pending<=reset_active;
                end
            endcase
        end else begin
            case (state)
                IDLE, HELD: begin
                    if (release_cs) begin cs_n<='1;state<=IDLE; end
                    else if (start) begin
                        tx_negedge<=edge_override ? tx_negedge_cfg : ~(mode[1]^mode[0]);
                        rx_negedge<=edge_override ? rx_negedge_cfg : mode[1]^mode[0];
                        lsb<=lsb_first; auto_select<=auto_cs;
                        div_latched<=divider; hold_end<=keep_cs;
                        bits_left<=bit_length; tx_started<=0;
                        edges_left<={bit_length,1'b0}; ticks<={1'b0,divider};
                        sck<=edge_override ? cpol_cfg : mode[1];
                        tx_latched<=tx_data;
                        tx_index<=lsb_first ? 7'd0 : first_index;
                        // For a new selection, settle the idle clock before CS.
                        state<=SETUP; rx_clear<=1;
                        mosi<=first_mosi;
                    end
                    else if(state==IDLE) sck<=edge_override ? cpol_cfg : mode[1];
                end
                SETUP: begin
                    if (ticks!=0) ticks<=ticks-1'b1;
                    else begin
                        cs_n<=~select_mask;
                        // The shared CS output has one falling-edge register.
                        // Leave a full programmed half-period after it asserts.
                        ticks<={1'b0,div_latched}+9'd1;
                        state<=SHIFT;
                    end
                end
                SHIFT: begin
                    if (ticks!=0) ticks<=ticks-1'b1;
                    else begin
                        ticks<={1'b0,div_latched};
                        sck<=~sck;
                        edges_left<=edges_left-1'b1;
                        if (rx_transition) begin
                            sample<=1;
                            bits_left<=bits_left-1'b1;
                            tx_started<=1;
                        end
                        if (tx_transition) begin
                            // The first TX edge may precede the first sample
                            // (CPHA=1); keep bit zero until at least one bit
                            // has been consumed, then prepare the next bit.
                            if((tx_started || (rx_transition && bits_left>1)) && bits_left!=0) begin
                                tx_index<=lsb ? tx_index+7'd1 : tx_index-7'd1;
                                mosi<=tx_latched[lsb ? tx_index+7'd1 : tx_index-7'd1];
                            end
                        end
                        if(edges_left==1) state<=FINISH;
                    end
                end
                FINISH: begin
                    if (ticks!=0) ticks<=ticks-1'b1;
                    else begin
                        if (!hold_end && auto_select) cs_n<='1;
                        state<=(hold_end || !auto_select) ? HELD : IDLE;
                        done<=1;
                    end
                end
                default: begin state<=IDLE;cs_n<='1;sck<=0;mosi<=0;end
            endcase
        end
    end
endmodule
