// Full-duplex, software-chunked single-lane SPI engine. PCLK is never gated.
module spi_flash_command #(
    parameter integer CS_COUNT = 2
) (
    input logic pclk, reset_active, reset_force, start, release_cs,
    input logic [127:0] tx_data,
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
    logic cpol, tx_negedge, rx_negedge, lsb, hold_end, auto_select;
    logic [127:0] tx_shift;
    logic sample, rx_clear;
    logic abort_pending;
    wire [6:0] first_bit=bit_length[6:0]-7'd1;
    logic [7:0] rx_count;
    logic [7:0] tx_count;
    logic [8:0] edges_left;
    logic tx_edge, rx_edge;

    always_comb begin
        if(edge_override) begin
            cpol=cpol_cfg;
            tx_negedge=tx_negedge_cfg;
            rx_negedge=rx_negedge_cfg;
        end else begin
            cpol=mode[1];
            tx_negedge=~(mode[1]^mode[0]);
            rx_negedge=mode[1]^mode[0];
        end
    end
    assign tx_edge=sck ? tx_negedge : !tx_negedge;
    assign rx_edge=sck ? rx_negedge : !rx_negedge;

    assign busy = state==SETUP || state==SHIFT || state==FINISH;
    assign held = state==HELD;

    // Sample half a PCLK after the actual SPI sampling edge. This keeps the
    // output-clock load outside the control loop and adds MISO input margin.
    always_ff @(posedge pclk) begin
        if (reset_active || abort_pending || rx_clear) begin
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
            sck<=0; mosi<=0; cs_n<='1; state<=IDLE;
            ticks<=0; div_latched<=0; bits_left<=0; tx_shift<=0;
            cpol<=0; tx_negedge<=1; rx_negedge<=0; lsb<=0; hold_end<=0; auto_select<=1;
            abort_pending<=1;
        end else if (reset_active || abort_pending) begin
            // Complete a high pulse at the programmed rate before releasing
            // the pins. Do not asynchronously truncate SCK on a short reset.
            case (sck)
                1'b1: if (ticks!=0) ticks<=ticks-1'b1;
                      else begin sck<=0; ticks<=0; end
                default: begin
                    sck<=0; mosi<=0; cs_n<='1; state<=IDLE;
                    ticks<=0; div_latched<=0; bits_left<=0; tx_shift<=0;
                    cpol<=0; tx_negedge<=1; rx_negedge<=0; lsb<=0; hold_end<=0; auto_select<=1;
                    abort_pending<=reset_active;
                end
            endcase
        end else begin
            case (state)
                IDLE, HELD: begin
                    if (release_cs) begin cs_n<='1;state<=IDLE; end
                    else if (start) begin
                        cpol<=edge_override ? cpol_cfg : mode[1];
                        tx_negedge<=edge_override ? tx_negedge_cfg : ~(mode[1]^mode[0]);
                        rx_negedge<=edge_override ? rx_negedge_cfg : mode[1]^mode[0];
                        lsb<=lsb_first; auto_select<=auto_cs;
                        div_latched<=divider; hold_end<=keep_cs;
                        bits_left<=bit_length; edges_left<={1'b0,bit_length,1'b0};
                        tx_count<=0; ticks<={1'b0,divider};
                        sck<=edge_override ? cpol_cfg : mode[1];
                        // For a new selection, settle the idle clock before CS.
                        state<=SETUP; rx_clear<=1;
                        tx_shift<=lsb_first ? tx_data : tx_data << (8'd128-bit_length);
                        if (mode[0]==0)
                            mosi<=lsb_first ? tx_data[0] : tx_data[first_bit];
                    end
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
                        if ((sck && rx_negedge) || (!sck && !rx_negedge)) begin
                            sample<=1;
                            bits_left<=bits_left-1'b1;
                        end
                        if ((sck && tx_negedge) || (!sck && !tx_negedge)) begin
                            if(tx_count!=0 && bits_left>1) begin
                                tx_shift<=lsb ? {1'b0,tx_shift[127:1]} : {tx_shift[126:0],1'b0};
                                mosi<=lsb ? tx_shift[1] : tx_shift[126];
                            end
                            if(tx_count!=8'hff)tx_count<=tx_count+1'b1;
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
