// ICS55 CDG package signal boundary. External clock; active-high reset.
// Power pads, ESD clamps, corners and fillers are inserted by physical design.
module rv32_asic_top #(parameter bit SRAM_SIM_MODEL=0) (
    input wire clk, reset, uart_rx,
    output wire uart_tx, spi_cs_n, spi_sck, spi_mosi,
    input wire spi_miso,
    output wire fault
);
    wire core_clk, pad_reset, core_uart_rx, core_spi_miso;
    wire core_uart_tx, core_spi_cs_n, core_spi_sck, core_spi_mosi, core_fault;
    // Input pads use a bidirectional library macro with OE tied low.
    wire clk_pad_net = clk;
    wire reset_pad_net = reset;
    wire uart_rx_pad_net = uart_rx;
    wire spi_miso_pad_net = spi_miso;

    tc_io_tri_pad u_clk_pad
        (.pad(clk_pad_net), .c2p(1'b0), .c2p_en(1'b0), .p2c(core_clk));
    tc_io_tri_schmitt_pad u_reset_pad
        (.pad(reset_pad_net), .c2p(1'b0), .c2p_en(1'b0), .p2c(pad_reset));
    tc_io_tri_pad u_uart_rx_pad
        (.pad(uart_rx_pad_net), .c2p(1'b0), .c2p_en(1'b0), .p2c(core_uart_rx));
    tc_io_tri_pad u_spi_miso_pad
        (.pad(spi_miso_pad_net), .c2p(1'b0), .c2p_en(1'b0), .p2c(core_spi_miso));
    tc_io_tri_pad u_uart_tx_pad
        (.pad(uart_tx), .c2p(core_uart_tx), .c2p_en(1'b1), .p2c());
    tc_io_tri_pad u_spi_cs_pad
        (.pad(spi_cs_n), .c2p(core_spi_cs_n), .c2p_en(1'b1), .p2c());
    tc_io_tri_pad u_spi_sck_pad
        (.pad(spi_sck), .c2p(core_spi_sck), .c2p_en(1'b1), .p2c());
    tc_io_tri_pad u_spi_mosi_pad
        (.pad(spi_mosi), .c2p(core_spi_mosi), .c2p_en(1'b1), .p2c());
    tc_io_tri_pad u_fault_pad
        (.pad(fault), .c2p(core_fault), .c2p_en(1'b1), .p2c());

    // Capture asynchronous assertion; release after two SYS rising edges.
    // Keep SYS running throughout reset so spi_fast can stop SCK safely.
    (* async_reg = "true", keep = 1 *) reg [1:0] reset_sync;
    always @(posedge core_clk or posedge pad_reset) begin
        if (pad_reset) reset_sync <= 2'b11;
        else           reset_sync <= {reset_sync[0], 1'b0};
    end

    rv32_soc #(.SRAM_SIM_MODEL(SRAM_SIM_MODEL)) u_soc (
        .clk(core_clk), .reset(reset_sync[1]),
        .uart_rx(core_uart_rx), .uart_tx(core_uart_tx),
        .spi_cs_n(core_spi_cs_n), .spi_sck(core_spi_sck),
        .spi_mosi(core_spi_mosi), .spi_miso(core_spi_miso), .fault(core_fault)
    );
endmodule
