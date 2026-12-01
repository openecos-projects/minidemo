// minidemo synthesis sources: ysyx_25010028 + optimized UART + spi_fast.
// Top module: minidemo. Read all sources as SystemVerilog.
// Paths are relative to the project root (.).
// Run tools from that directory; for tools supporting -f: -f rtl/core.f
// Headers are resolved through +incdir+; no extra project defines are required.
// Synthesis constraints: backend/constraints/synthesis.sdc
// STA constraints:       backend/constraints/sta.sdc

+incdir+rtl/include
+incdir+ip/uart/rtl

rtl/vendor/ysyx_25010028.v
rtl/spi_fast/spi_flash.v
ip/uart/rtl/raminfr.v
ip/uart/rtl/uart_apb.v
ip/uart/rtl/uart_receiver.v
ip/uart/rtl/uart_regs.v
ip/uart/rtl/uart_rfifo.v
ip/uart/rtl/uart_sync_flops.v
ip/uart/rtl/uart_tfifo.v
ip/uart/rtl/uart_transmitter.v
rtl/minidemo.sv
