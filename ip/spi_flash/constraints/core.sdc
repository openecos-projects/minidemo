# Conservative core screening, including posedge/negedge PCLK crossings.
# This is NOT a package/board SPI I/O signoff constraint.
# MISO is given 0.5 ns before the earliest half-cycle capture; no multicycle.
# For an actual part, separately budget SCK->Flash->MISO and MOSI/CS pin timing.
if {![info exists PCLK_PERIOD]} {set PCLK_PERIOD 10.0}
create_clock -name PCLK -period $PCLK_PERIOD [get_ports pclk]
set_clock_uncertainty -setup 0.15 [get_clocks PCLK]
set_clock_uncertainty -hold 0.05 [get_clocks PCLK]
set_input_delay -max 0.5 -clock PCLK [get_ports {paddr* pwdata* pstrb* psel penable pwrite spi_miso}]
set_input_delay -min 0.0 -clock PCLK [get_ports {paddr* pwdata* pstrb* psel penable pwrite spi_miso}]
set_output_delay -max 0.5 -clock PCLK [get_ports {prdata* pready pslverr irq spi_mosi spi_sck spi_cs_n*}]
set_output_delay -min 0.0 -clock PCLK [get_ports {prdata* pready pslverr irq spi_mosi spi_sck spi_cs_n*}]
set_input_transition 0.10 [get_ports {paddr* pwdata* pstrb* psel penable pwrite spi_miso}]
set_load 0.05 [get_ports {prdata* pready pslverr irq spi_mosi spi_sck spi_cs_n*}]
# Async assert; removal is handled by the eight-stage reset synchronizer.
set_false_path -from [get_ports presetn]
