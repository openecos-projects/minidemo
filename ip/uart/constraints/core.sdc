# CX55 prelayout screening. UART_RX is asynchronous, ending at its first
# synchronizer stage. Modem inputs must be synchronized by the integrator.
if {![info exists PCLK_PERIOD]} {set PCLK_PERIOD 10.0}
create_clock -name PCLK -period $PCLK_PERIOD [get_ports clk]
set_clock_uncertainty -setup 0.15 [get_clocks PCLK]
set_clock_uncertainty -hold 0.05 [get_clocks PCLK]
set_input_delay -max 0.5 -clock PCLK [get_ports {in_psel in_penable in_pprot* in_paddr* in_pwrite in_pwdata* in_pstrb* modem_inputs*}]
set_input_delay -min 0 -clock PCLK [get_ports {in_psel in_penable in_pprot* in_paddr* in_pwrite in_pwdata* in_pstrb* modem_inputs*}]
set_input_transition 0.1 [get_ports {in_psel in_penable in_pprot* in_paddr* in_pwrite in_pwdata* in_pstrb* modem_inputs* uart_rx}]
set_output_delay -max 0.5 -clock PCLK [get_ports {in_pready in_pslverr in_prdata* uart_tx irq rts dtr}]
set_output_delay -min 0 -clock PCLK [get_ports {in_pready in_pslverr in_prdata* uart_tx irq rts dtr}]
set_load 0.05 [get_ports {in_pready in_pslverr in_prdata* uart_tx irq rts dtr}]
set_false_path -from [get_ports resetn]
set_false_path -from [get_ports uart_rx]
