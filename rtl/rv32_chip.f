// Synthesis top rv32_asic_top; link CX55 IO and SRAM Liberty blackboxes.
// Simulation must add the appropriate IO and SRAM models separately.
+define+PDK_CX55_CDG
-f rtl/rv32_soc.f
lib/tc_io.sv
rtl/i2c_pad.sv
rtl/rv32_asic_top.sv
rtl/gpio_pad.sv
