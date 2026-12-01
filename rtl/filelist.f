// Chip RTL for synthesis: top = asic_top. Read as SystemVerilog.
// Paths relative to minidemo/. Link CX55 N55 P65_1233_PBMUX from IO Liberty.
// Do NOT synthesize the vendor simulation model or select PDK_BEHAV.
// Core-only sources/constraints use top=minidemo and rtl/core.f.
+define+PDK_CX55
-f rtl/core.f
lib/tc_io.sv
rtl/asic_top.sv
