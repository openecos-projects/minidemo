# ecos_i2c / original apb4_i2c; CX55 ns,pF. SCL is data, not a core clock.
if {![info exists PERIOD]} {set PERIOD 5.0}
create_clock -name PCLK -period $PERIOD [get_ports apb4_pclk]
set_clock_uncertainty -setup 0.20 [get_clocks PCLK]
set_clock_uncertainty -hold 0.10 [get_clocks PCLK]
set_clock_transition 0.10 [get_clocks PCLK]
set_input_delay -max 0.5 -clock PCLK [get_ports {apb4_paddr* apb4_pprot* apb4_psel apb4_penable apb4_pwrite apb4_pwdata* apb4_pstrb*}]
set_input_delay -min 0.1 -clock PCLK [get_ports {apb4_paddr* apb4_pprot* apb4_psel apb4_penable apb4_pwrite apb4_pwdata* apb4_pstrb*}]
set_input_delay -max 0 -clock PCLK [get_ports {i2c_scl_i i2c_sda_i apb4_presetn}]
set_input_delay -min 0 -clock PCLK [get_ports {i2c_scl_i i2c_sda_i apb4_presetn}]
set_input_transition 0.1 [all_inputs]
set_output_delay -max 0.5 -clock PCLK [all_outputs]
set_output_delay -min 0.0 -clock PCLK [all_outputs]
set_load 0.05 [all_outputs]
set_max_transition 0.75 [current_design]
set_max_fanout 16 [current_design]
# The first synchronizer stage alone receives asynchronous pad input.
# First-Q to second-D and all filtering/clock-stretch logic stay timed.
set_false_path -from [get_ports {i2c_scl_i i2c_sda_i}]
set_false_path -from [get_ports apb4_presetn]
set_propagated_clock [all_clocks]
