# Mainline validation

The selected design is RV32IMC with a 4 KiB Boot ROM, 64 KiB SRAM, UART,
read-only SPI Flash mapping, I²C, PLIC, GPIO/PINMUX, Timer, PWM and WDG/reset
management. The package signal wrapper uses 19 CDG pads. The implementation
target is SYS 100 MHz / SPI 50 MHz with the pinned 9TSVT PDK configuration.

Load the [tool environment](SETUP.md) and [PDK configuration](PDK.md), then run
from the repository root with a new run name:

```sh
python3 backend/ics55_main/limited.py -- python3 sim/rv32/mainline.py --run example
```

The same entry supports `--stage functional`, `--stage backend`, and
`--stage audit`. Run these stages in order with the same name. Stage directories
are created exclusively: a failed or completed stage is preserved. Select a new
name for a new attempt. `--stage backend --reuse-backend` accepts a separately
completed backend run only after its content audit passes, and additionally
runs mapped UART recovery scenarios. No result is accepted merely from its
Git revision or directory name.
Use `--backend-run <name>` when the selected physical result is an isolated
geometry repair of the same logical design. Supply the same selection for the
backend and audit stages. The physical-stage manifest binds the repair driver,
parent database, independent DRC report and router; it is not a functional-model
input. Instructions are in the [backend flow](../backend/ics55_main/README.md).

Functional evidence is under `build/mainline/<run>/functional/`; synthesis,
placement, routing and STA evidence is under `build/pdk_ics55_main/<run>/`.
Backend stage logs and final combined audits are under
`build/mainline/<run>/{backend,audit}/`. Each stage binds its source snapshot,
commands, exit codes, log digests and a complete child-artifact inventory; individual build manifests bind compiler
inputs, models, flags, tool executables and compiled binaries.
Markdown and the versioned backend summary are report outputs. The orchestration
entry's digest is recorded as provenance; the invoked test/build drivers remain
required source inputs. Final audit tests this distinction with tracked RTL,
model, library, Makefile, driver and report mutations.

| Check | Required coverage |
|---|---|
| Build and evidence | Recursive dependencies, changed tools/flags/headers, failed rebuild, changed binary/log, content-based source audit |
| ROM | Firmware-to-macro content identity, RTL bus errors/backpressure/reset, both response latencies, all 1024 words in the original Icarus model and checked Icarus/Verilator adapter, invalid/X rejection, library-mapped simulation and five-corner standalone PPA |
| Recovery | Random SRAM initial state, CRC and bounds, blank/corrupt Flash, GPIO0 hold boundary, partial magic timeouts, UART framing faults at each magic byte and complete packets at different polling phases, queued suffixes including a 48 ms gap and an embedded packet, retry, data and BSS initialization |
| Actual interconnect | Three seeds, SRAM scoreboard, ROM/SRAM/peripheral I/D competition, byte writes, held responses, warm reset, external I²C state, Flash aborts |
| Negative controls | Wrong response owner, broken backpressure, missing BSS initialization |
| Applications | Full peripheral/interrupt/reboot program and reference-checked SRAM/Flash, branch, memory, multiply, divide and IRQ workloads |
| Mapped system | Exact RTL/vendor-SRAM/gate cycle match at two Flash delays; CDG four-state checks; nine RTL/mapped recovery comparisons including both GPIO0 boundaries, partial magic, shifted continuous framing errors and a queued embedded packet |
| Implementation | 32 real SRAM macros, one website-generated ROM macro, 19 CDG pads, constraint audit, physical netlist equivalence and injected failures, estimated-RC connection coverage |
| Routed internal SoC | No missing signal nets, zero supported LEF-rule DRC, nonnegative setup/hold and no electrical violations in all five 100 MHz library views |

Recovery simulations run up to eight independent cases at a time in the same
bounded stage. The audit checks both send buffers, Flash contents, scenario
identity and exact cycle results. Use separate limited invocations for long
stages on slower hosts to keep each run within the two-hour service limit.

The standalone ROM PPA report retains prelayout electrical violations. The
physical flow repairs the integrated design with CTS and load buffering; it
must pass its own post-route checks. TT frequency exploration is reported
separately from the required five-corner 100 MHz target.

The supplied ROM is compiled for 100 MHz UART recovery. Normal Flash-boot
application frequency sweeps configure the application's UART independently.
The Flash image format and GPIO0 startup requirement are specified in the
[Boot ROM contract](../ip/bootrom/README.md).

This acceptance covers digital behavior and internal signal implementation.
Post-route timing uses typical global-route estimated RC at five library PVT
corners, without extraction or OCV. The package signal wrapper is mapped and
functionally checked; package routing, complete IO/ESD/POC integration, physical
CDC/RDC, DFT/MBIST and foundry DRC/LVS remain separate implementation work.
Power-network integration is outside this flow.

Final audit revalidates compiled binaries, their source/model and tool digests, packed images,
and every recorded child artifact. It compares backend evidence with the previous stage audit and checks the executed timing scripts, libraries, ODB, SDC, and SPEF. The required five library corners at 100 MHz are
fixed by `backend/ics55_main/acceptance.py`; run outputs cannot lower this requirement.
