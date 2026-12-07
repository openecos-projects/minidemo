#========================================================================
# rv32_soc / CX55 H7CR + banked SRAM / fast SPI reader. Units: ns, pF.
# Top: rv32_soc. Reference style: ECOS_SoC2609/asic_top{,_sta}.tcl.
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
set_output_delay 0.50 -max -clock SYS [get_ports {uart_tx fault i2c_scl_release i2c_sda_release}]
set_output_delay 0.00 -min -clock SYS [get_ports {uart_tx fault i2c_scl_release i2c_sda_release}]

# Fixed device/board budget: Flash tCLQV <=7 ns plus 1.1 ns board allowance.
# Do not reduce this budget when increasing SYS/SPI frequency.
set spi_max_input_delay 8.1
set_input_delay $spi_max_input_delay -max -clock SPI_SCK -clock_fall [get_ports spi_miso]
set_input_delay -0.10 -min -clock SPI_SCK -clock_fall [get_ports spi_miso]
set_output_delay  5.10 -max -clock SPI_SCK [get_ports {spi_mosi spi_cs_n}]
set_output_delay -5.10 -min -clock SPI_SCK [get_ports {spi_mosi spi_cs_n}]

set_input_transition 0.10 [get_ports {reset uart_rx spi_miso i2c_scl_i i2c_sda_i}]
set_load 0.05 [get_ports {uart_tx fault spi_sck spi_mosi spi_cs_n i2c_scl_release i2c_sda_release}]
set_max_transition 0.75 [current_design]
set_max_fanout 16 [current_design]
# spi_sck is a generated-clock output, not a data output: no output_delay.

#========================================================
# Timing exception (only RTL-proven inactive/async edges)
#========================================================
# uart_rx reaches only the first synchronizer D; FF boundaries stop this
# exception. The first-Q -> second-D path and all RX logic remain timed.
set_false_path -from [get_ports uart_rx]
# spi_miso reaches only the falling-edge spi_miso_capture flop. Consumed
# samples are taken 2 SYS periods after SCK falling; the intervening sample
# cannot affect control/data outputs (ip/spi_fast/formal/run.py).
# Setup checks the consumed edge; hold retains the next SCK-fall launch.
set_multicycle_path -setup 2 -end -from [get_ports spi_miso]
set_multicycle_path -hold  1 -end -from [get_ports spi_miso]
# MOSI updates only at SCK falling, not at the coincident rising-edge launch.
set_multicycle_path -hold 1 -start -from [get_clocks SYS] -to [get_ports spi_mosi]
# CS assertion is >=1.5 SYS before first SCK rise; release >=2.5 SYS after last.
set_multicycle_path -setup 2 -start -from [get_clocks SYS] -to [get_ports spi_cs_n]
set_multicycle_path -hold  2 -start -from [get_clocks SYS] -to [get_ports spi_cs_n]

# STA: propagate mapped clock cells; read SPEF before this file after routing.
set_propagated_clock [all_clocks]

# SRAM characterized default margin controls are physically tied in RTL.
set_case_analysis 0 [get_pins -hierarchical */MARE]
set_case_analysis 0 [get_pins -hierarchical {*/MAR[0] */MAR[1] */MAR[2]}]
set_case_analysis 1 [get_pins -hierarchical {*/MAR[3]}]

# I2C open-drain feedback reaches only the first stage of two-flop synchronizers.
set_input_delay 0 -max -clock SYS [get_ports {i2c_scl_i i2c_sda_i}]
set_input_delay 0 -min -clock SYS [get_ports {i2c_scl_i i2c_sda_i}]
set_false_path -from [get_ports {i2c_scl_i i2c_sda_i}]

# GPIO package inputs enter two-stage synchronizers; only the first D is exempt.
set_input_delay 0 -max -clock SYS [get_ports gpio_i*]
set_input_delay 0 -min -clock SYS [get_ports gpio_i*]
set_input_transition 0.1 [get_ports gpio_i*]
set_false_path -from [get_ports gpio_i*]
set_output_delay 0.5 -max -clock SYS [get_ports {gpio_o* gpio_oe*}]
set_output_delay 0 -min -clock SYS [get_ports {gpio_o* gpio_oe*}]
set_load 0.05 [get_ports {gpio_o* gpio_oe*}]

# Timer external inputs: exempt only package GPIO -> first synchronizer D.
set_false_path -from [get_ports gpio_i*] -to [get_pins -hierarchical {gptimer_ext_meta/D gptimer_cap_meta/D}]

# WDG external tick: only the package source to first synchronizer D is asynchronous.
set_false_path -from [get_ports {gpio_i[5]}] -to [get_pins -hierarchical wdg_rtc_meta/D]
