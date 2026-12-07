#========================================================================
# rv32_asic_top / CX55 H7CR + N55 IO + banked SRAM. Units: ns, pF.
# Top: rv32_asic_top. Reference style: ECOS_SoC2609/asic_top{,_sta}.tcl.
# Standalone SDC; no flow_com or other constraint file is required.
# Apply after link. Package boundary with actual pad arcs, before CTS/extraction.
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
# Package reset is asynchronous and reaches only the two reset synchronizer
# set pins. Their output drives internal reset; downstream recovery/removal
# remains timed. An external minimum reset pulse must cover multiple SYS cycles.
set_input_delay 0.00 -max -clock SYS [get_ports reset]
set_input_delay 0.00 -min -clock SYS [get_ports reset]
set_false_path -from [get_ports reset]
set_input_delay  0.00 -max -clock SYS [get_ports uart_rx]
set_input_delay  0.00 -min -clock SYS [get_ports uart_rx]
set_output_delay 0.50 -max -clock SYS [get_ports {uart_tx fault}]
set_output_delay 0.00 -min -clock SYS [get_ports {uart_tx fault}]

# Fixed device/board budget: Flash tCLQV <=7 ns plus 1.1 ns board allowance.
# Do not reduce this budget when increasing SYS/SPI frequency.
set spi_max_input_delay 8.1
set_input_delay $spi_max_input_delay -max -clock SPI_SCK -clock_fall [get_ports spi_miso]
set_input_delay -0.10 -min -clock SPI_SCK -clock_fall [get_ports spi_miso]
set_output_delay  5.10 -max -clock SPI_SCK [get_ports {spi_mosi spi_cs_n}]
set_output_delay -5.10 -min -clock SPI_SCK [get_ports {spi_mosi spi_cs_n}]

set_input_transition 0.10 [get_ports {reset uart_rx spi_miso}]
# Explicit package/board load assumption; replace with extracted board values.
set_load 5.0 [get_ports {uart_tx fault spi_sck spi_mosi spi_cs_n}]
# Core slew target applies to core nets. N55 pad outputs use their own Liberty
# limits (5 ns), since a 5 pF board net is not a 50 fF standard-cell load.
set_max_transition 0.75 [get_pins -hierarchical {u_soc.*/* chip_buf_*/* reset_sync_*/*}]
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

# Native open-drain I2C: data control stays timed; pad input is asynchronous.
set_input_delay 0 -max -clock SYS [get_ports {i2c_scl i2c_sda}]
set_input_delay 0 -min -clock SYS [get_ports {i2c_scl i2c_sda}]
set_false_path -from [get_ports {i2c_scl i2c_sda}]
set_output_delay 0.5 -max -clock SYS [get_ports {i2c_scl i2c_sda}]
set_output_delay 0.0 -min -clock SYS [get_ports {i2c_scl i2c_sda}]
set_input_transition 0.1 [get_ports {i2c_scl i2c_sda}]
set_load 5.0 [get_ports {i2c_scl i2c_sda}]

# Package GPIO input/readback is asynchronous; constrain all beyond first stage.
set_input_delay 0 -max -clock SYS [get_ports gpio*]
set_input_delay 0 -min -clock SYS [get_ports gpio*]
set_input_transition 0.1 [get_ports gpio*]
set_false_path -to [get_pins -hierarchical u_soc.gpio_*_meta/D]
set_output_delay 0.5 -max -clock SYS [get_ports gpio*]
set_output_delay 0 -min -clock SYS [get_ports gpio*]
# Dynamic output-enable characterization supports up to 0.5 pF external load.
# Apply the same output timing budget to data and direction control.
set_load 0.5 [get_ports gpio*]

# Timer external inputs: exempt only package GPIO -> first synchronizer D.
set_false_path -from [get_ports gpio*] -to [get_pins -hierarchical {u_soc.gptimer_ext_meta/D u_soc.gptimer_cap_meta/D}]

# WDG external tick: only the package source to first synchronizer D is asynchronous.
set_false_path -from [get_ports {gpio[5]}] -to [get_pins -hierarchical u_soc.wdg_rtc_meta/D]
