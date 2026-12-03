// minidemo old_release: original CPU + old_ip UART + old_ip SPI Flash.
// Top: minidemo. Read all sources as SystemVerilog.
// Paths are relative to old_release/; run tools from that directory.
// uart_apb.v includes uart16550/*.v; do not compile those modules again.

+incdir+rtl/include
+incdir+rtl/vendor/old_ip/spi/rtl
+incdir+rtl/vendor/old_ip/uart/rtl

rtl/vendor/ysyx_25010028.v
rtl/vendor/old_ip/spi/rtl/spi_defines.v
rtl/vendor/old_ip/spi/rtl/spi_clgen.v
rtl/vendor/old_ip/spi/rtl/spi_shift.v
rtl/vendor/old_ip/spi/rtl/spi_top.v
rtl/vendor/old_ip/spi/rtl/spi_flash.v
rtl/vendor/old_ip/uart/rtl/uart_apb.v
rtl/minidemo.sv
