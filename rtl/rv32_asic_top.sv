// ICS55 CDG package signal boundary. External clock; active-high reset.
// Power pads, ESD clamps, corners and fillers are inserted by physical design.
module rv32_asic_top #(parameter bit SRAM_SIM_MODEL=0) (
    input wire clk, reset, uart_rx,
    output wire uart_tx, spi_cs_n, spi_sck, spi_mosi,
    input wire spi_miso,
    inout wire i2c_scl,i2c_sda,
    inout wire [7:0] gpio,
    output wire fault
);
    wire [7:0] core_gpio_i,core_gpio_o,core_gpio_oe;
    wire core_i2c_scl,core_i2c_sda,core_i2c_scl_release,core_i2c_sda_release;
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

    // Open-drain pads must keep the receiver enabled while driving low.
    // External board pull-ups are required; only zero or high impedance is driven.
    ecos_i2c_pad u_i2c_scl_pad
        (.pad(i2c_scl),.release_line(core_i2c_scl_release),.sense(core_i2c_scl));
    ecos_i2c_pad u_i2c_sda_pad
        (.pad(i2c_sda),.release_line(core_i2c_sda_release),.sense(core_i2c_sda));

    for(genvar pin=0;pin<8;pin=pin+1)begin: gpio_pads
        ecos_gpio_pad u_gpio_pad(.pad(gpio[pin]),.data(core_gpio_o[pin]),.enable(core_gpio_oe[pin]),.sense(core_gpio_i[pin]));
    end
    // Capture asynchronous assertion; release after two SYS rising edges.
    // Keep SYS running throughout reset so spi_fast can stop SCK safely.
    (* async_reg = "true", keep = 1 *) reg [1:0] reset_sync;
    always @(posedge core_clk or posedge pad_reset) begin
        if (pad_reset) reset_sync <= 2'b11;
        else           reset_sync <= {reset_sync[0], 1'b0};
    end

    rv32_soc #(.SRAM_SIM_MODEL(SRAM_SIM_MODEL)) u_soc (
        .clk(core_clk), .reset(reset_sync[1]),
        .gpio_i(core_gpio_i),.gpio_o(core_gpio_o),.gpio_oe(core_gpio_oe),
        .uart_rx(core_uart_rx), .uart_tx(core_uart_tx),
        .spi_cs_n(core_spi_cs_n), .spi_sck(core_spi_sck),
        .spi_mosi(core_spi_mosi), .spi_miso(core_spi_miso), .fault(core_fault),
        .i2c_scl_i(core_i2c_scl),.i2c_sda_i(core_i2c_sda),
        .i2c_scl_release(core_i2c_scl_release),.i2c_sda_release(core_i2c_sda_release)
    );
endmodule
