module rv32_asic_test #(parameter bit SRAM_SIM_MODEL=0) (
    input wire [7:0] gpio_i,
    output wire [7:0] gpio_o,gpio_oe,
    input wire clk,reset,uart_rx,spi_miso,i2c_scl_i,i2c_sda_i,
    output wire uart_tx,spi_cs_n,spi_sck,spi_mosi,fault,
    output wire i2c_scl_release,i2c_sda_release
);
    tri [7:0] gpio;
    for(genvar pin=0;pin<8;pin=pin+1)begin: external_gpio
        assign gpio[pin]=gpio_oe[pin] ? 1'bz : gpio_i[pin];
    end
    assign gpio_o=(gpio & chip.core_gpio_oe) | (chip.core_gpio_o & ~chip.core_gpio_oe);
    assign gpio_oe=chip.core_gpio_oe;
    tri1 scl,sda;
    assign scl=i2c_scl_i ? 1'bz : 1'b0;
    assign sda=i2c_sda_i ? 1'bz : 1'b0;
    rv32_asic_top #(.SRAM_SIM_MODEL(SRAM_SIM_MODEL)) chip (
        .clk(clk),.reset(reset),.uart_rx(uart_rx),.uart_tx(uart_tx),
        .spi_miso(spi_miso),.spi_cs_n(spi_cs_n),.spi_sck(spi_sck),.spi_mosi(spi_mosi),
        .gpio(gpio),.fault(fault),.i2c_scl(scl),.i2c_sda(sda)
    );
    assign i2c_scl_release=chip.core_i2c_scl_release;
    assign i2c_sda_release=chip.core_i2c_sda_release;
endmodule
