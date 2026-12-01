# OpenSTA SPI timing evaluation

The final entry point is `python3 eval/yosys/fast/evaluate.py --sta /path/to/sta`.
See [the controller validation](../../../sim/acceptance/REPORT.md). The cell library is CX55 H7CR.

The final netlist is `out/fast_read_io/mapped_netlist.v`. The evaluator propagates
mapped SCK cell delays, includes a 0.1 ns clock-uncertainty allowance and 0.05 pF
output loads, and checks register, MISO, MOSI/CS and APB setup/hold paths. No pad,
CTS, wire RC, SI or full-SoC timing is included. Seven available Liberty corners
are evaluated without changing the netlist between corners.

## Clocks and enabled edges

Let P be the PCLK period. SCK has period 2P, rising at 0.5P and falling at 1.5P:
`create_generated_clock -edges {2 4 6}`. This clock definition applies to the fast-reader configuration.

- MISO launched at SCK falling (1.5P) is sampled at PCLK 3P. PCLK 2P is disabled.
  Setup 2/end + hold 1/end models that exact enabled edge, not an extra free cycle.
- MOSI changes on SCK falling. Its setup window to SCK rising is P; no setup
  multicycle is used. Hold 1/start removes only the disabled coincident launch.
- CS assertion is at least 1.5P before the first rising edge; release is at least
  2.5P after the last. Setup 2/start + hold 2/start conservatively checks 1.5P.
- RTL simulation asserts the internal phase agrees with SCK during transfers.
  The independent pin-level regression checks the actual timings and data.

## External budgets

- `n25q_model`: tCLQV/tCLQX=5/1 ns, MOSI setup/hold=1.75/3 ns, CS=4/4 ns.
- `ecos_soc_sdc`: input max=0.35*T_SCK+1.1 ns, min=-0.1 ns;
  output max/min=+5.1/-5.1 ns. This budget shrinks with frequency.
- `n25q_board`: max(5 ns,0.35*T_SCK)+1.1 ns on MISO, min=-0.1 ns;
  outputs retain +5.1/-5.1 ns. This conservative envelope does not let the
  device's 5 ns delay disappear as frequency increases.

Evidence is in `out/corners_io` and `out/boundary`. Each result binds its
mapped netlist and constraints by SHA-256.

These are pre-layout exploration reports. A positive result is not routed signoff.
