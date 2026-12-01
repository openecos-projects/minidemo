#========================================================================
# minidemo / CX55 H7CR / general SPI Flash, mode-0 profile. Units: ns, pF.
# Top: minidemo. Reference style: ECOS_SoC2609/asic_top{,_sta}.tcl.
# Standalone SDC; no flow_com or other constraint file is required.
# Apply after link. Core boundary only: no pads/PLL/CTS/board extraction.
#========================================================================

#========================================================
# Define original clock
#========================================================
# 100 MHz SYS, 50 MHz SPI. Override SYS_PERIOD_NS before source for a sweep.
if {![info exists SYS_PERIOD_NS]} {set SYS_PERIOD_NS 10.0}
create_clock -name SYS -period $SYS_PERIOD_NS [get_ports clk]
set_clock_uncertainty -setup 0.20 [get_clocks SYS]
# Hold budget is independent of SYS period; lowering frequency does not fix hold.
set_clock_uncertainty -hold  0.10 [get_clocks SYS]
set_clock_transition 0.10 [get_clocks SYS]

#========================================================
# Define generated clock
#========================================================
# SCK toggles on SYS falling edges: /2 and a half-SYS-period phase shift.
create_generated_clock -name SPI_SCK -source [get_ports clk] \
    -edges {2 4 6} [get_ports spi_sck]
set_clock_uncertainty -setup 0.20 [get_clocks SPI_SCK]
set_clock_uncertainty -hold  0.10 [get_clocks SPI_SCK]
set_clock_transition 0.10 [get_clocks SPI_SCK]
# Both clocks are related. No asynchronous clock groups or baud-rate clock.

#========================================================
# IO constraint
#========================================================
# reset must be clean and externally synchronized to SYS. Keep both CPU
# synchronous-reset setup/hold and peripheral recovery/removal checks.
set_input_delay  0.50 -max -clock SYS [get_ports reset]
set_input_delay  0.10 -min -clock SYS [get_ports reset]
set_input_delay  0.00 -max -clock SYS [get_ports uart_rx]
set_input_delay  0.00 -min -clock SYS [get_ports uart_rx]
set_output_delay 0.50 -max -clock SYS [get_ports {uart_tx fault}]
set_output_delay 0.00 -min -clock SYS [get_ports {uart_tx fault}]

set spi_period [expr {2.0*$SYS_PERIOD_NS}]
# N25Q tCLQV >=5 ns + ECOS 1.1 ns extra input budget; retain old IO hold/setup.
set spi_max_input_delay [expr {max(5.0,0.35*$spi_period)+1.1}]
set_input_delay $spi_max_input_delay -max -clock SPI_SCK -clock_fall [get_ports spi_miso]
set_input_delay -0.10 -min -clock SPI_SCK -clock_fall [get_ports spi_miso]
set_output_delay  5.10 -max -clock SPI_SCK [get_ports {spi_mosi spi_cs_n}]
set_output_delay -5.10 -min -clock SPI_SCK [get_ports {spi_mosi spi_cs_n}]

set_input_transition 0.10 [get_ports {reset uart_rx spi_miso}]
set_load 0.05 [get_ports {uart_tx fault spi_sck spi_mosi spi_cs_n}]
set_max_transition 0.75 [current_design]
set_max_fanout 16 [current_design]
# spi_sck is a generated-clock output, not a data output: no output_delay.

#========================================================
# Timing exception (only RTL-proven inactive/async edges)
#========================================================
# uart_rx reaches only the first synchronizer D; FF boundaries stop this
# exception. The first-Q -> second-D path and all RX logic remain timed.
set_false_path -from [get_ports uart_rx]
# Mode-0 MSB-first profile: both reader and command engine sample MISO
# 0.5 SYS after SCK rising, >=1.5 SYS after its previous falling edge.
# DIV=0 is the fastest permitted transfer; larger DIV adds margin.
# This file does not certify modes 1..3 or independent edge overrides.
set_multicycle_path -setup 2 -end -from [get_ports spi_miso]
set_multicycle_path -hold  1 -end -from [get_ports spi_miso]
# MOSI updates only at SCK falling, not at the coincident rising-edge launch.
set_multicycle_path -hold 1 -start -from [get_clocks SYS] -to [get_ports spi_mosi]
# General IP registers external CS on SYS falling edges. Setup is checked
# with the default one-SCK-half-period relationship; no setup multicycle.
# CS changes only outside SPI sampling edges, >=1 SYS after the last rise.
set_multicycle_path -hold 1 -start -from [get_clocks SYS] -to [get_ports spi_cs_n]

# STA: propagate mapped clock cells; read SPEF before this file after routing.
set_propagated_clock [all_clocks]

# Output mux ownership switches only while external CS is high. The selected
# engine then waits the programmed CS gap before serial clocks start. These
# two selector-to-MOSI arcs cannot launch sampled serial data. Keep selector
# paths to the CS register and all internal engine logic fully timed.
set_false_path -from [get_cells {u_flash_owner u_flash_manual_owner}] -to [get_ports spi_mosi]
