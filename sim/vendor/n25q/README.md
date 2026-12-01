# ECOS N25Q model provenance

Copied verbatim from:
`ECOS_SoC2609/old_ip/spiFlash/N25Q128A13E_VG12`

The code/include files and sim/sfdp.vmf are covered by SHA256SUMS, checked from
the minidemo root. All original notices remain. No protocol/model code was edited.

This is the ECOS vendor-model copy, not an assertion that it is pristine Micron
release code. Its existing changes around N25Qxxx.v:2033–2052 suppress DQ1 X and
halve Fast Read delay. TimingData.h sets integer TC=9 ns and TR=18 ns. Consequently
it is not sufficient by itself to validate worst-case MISO timing or exact fC/fR.

spi_vendor_tb.sv wraps DQ1 with tCLQX=1 ns / tCLQV=5 ns and an X interval, and
checks fC=108 MHz without integer rounding. The unchanged model supplies all
command/address/data behavior and its existing timing checks. Four deliberate
faults must be detected by the regression, including a delayed MISO and overspeed.

Run `python3 sim/vendor_regression.py` after generating the final mapped netlist.
This requires Icarus/VVP; IVERILOG and VVP environment variables override paths.
