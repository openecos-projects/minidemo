# Mainline validation

The selected design is RV32IMC with a 4 KiB Boot ROM, 64 KiB SRAM, UART,
read-only SPI Flash mapping, I²C, PLIC, GPIO/PINMUX, Timer, PWM and WDG/reset
management. The package signal wrapper uses 19 CDG pads. The implementation
target is SYS 100 MHz / SPI 50 MHz with the pinned 9TSVT PDK configuration.

Load the [tool environment](SETUP.md) and [PDK configuration](PDK.md), then run
from the repository root with a new run name. Use one limited service per
stage so the combined runtime can exceed two hours.

```sh
set -e
. .local/pdk-main.env
run_name=example
for stage in functional backend audit; do
    python3 backend/ics55_main/limited.py -- python3 sim/rv32/mainline.py \
        --run "$run_name" --stage "$stage"
done
```

The default `--stage all` runs all three stages in one process. Each stage
requires an unused output directory and preserves failed runs. Select a new
name for a new attempt. `--stage backend --reuse-backend` accepts a separately
completed backend run only after its content audit passes, and additionally
runs mapped UART recovery scenarios. No result is accepted merely from its
Git revision or directory name.
Use `--backend-run <name>` when the selected physical result is an isolated
geometry repair of the same logical design. Supply the same selection for all
three stages. The physical-stage manifest binds the repair driver,
parent database, independent DRC report and router; it is not a functional-model
input. Instructions are in the [backend flow](../backend/ics55_main/README.md).

The accepted five-column placement used a local reroute. If the initial
`backend_audit` stops on MET1 spacing after gate simulation, inspect
`post_route/drc.rpt` and `backend/backend_audit.json`. For matching access
markers, follow the `--avoid-marked-access` example in the backend flow.
Keep the original run and select fresh repair and acceptance names.
Check that every required timing view, gate simulation and input audit
passes before accepting the repaired run. The recorded runs are
`density_floorplan_05` (parent), `pre_ip9t_02_access` (repair) and
`pre_ip9t_02_checked` (acceptance and layout screen).

## Run directory

Each run uses `build/runs/<run>/`. A standalone backend and the functional
stage can share the same name. Use `--reuse-backend` to consume an existing
implementation. When `--backend-run` selects another run, the backend stage
adds relative links to its implementation directories after the checks pass.

| Path within the run | Contents |
|---|---|
| `functional/` | RTL regression, firmware, recovery and application benchmarks |
| `synthesis/`, `chip/`, `sta/` | Mapped SoC and chip, prelayout timing and constraints |
| `physical/`, `post_route/` | Floorplan, placement, CTS, routed ODB/DEF/netlist, independent checks and timing |
| `equivalence/`, `verification/`, `parasitic_audit/` | Netlist comparison, mapped simulation and estimated RC coverage |
| `backend/`, `audit/` | Backend review, gate recovery, SPI and program replay, combined stage records |
| `drc/`, `gds/` | Optional layout screen and GDS candidates, outside mainline acceptance |

The three stage records are `functional/results.json`, `backend/results.json`
and `audit/results.json`. Preserve link targets when archiving a run. Recorded
commands, manifests and timing scripts can require their original absolute paths.

## Evidence and checks

Each stage binds its source snapshot, commands, exit codes, log digests and a
complete child-artifact inventory. Individual build manifests bind compiler
inputs, models, flags, tool executables and compiled binaries.
Markdown and the versioned backend summary are report outputs. The orchestration
entry's digest is recorded as provenance; the invoked test/build drivers remain
required source inputs. Final audit tests this distinction with tracked RTL,
model, library, Makefile, driver and report mutations.

| Check | Required coverage |
|---|---|
| Build and evidence | Recursive dependencies, changed tools/flags/headers, failed rebuild, changed binary/log, content-based source audit |
| ROM | Firmware-to-macro content identity, RTL bus errors/backpressure/reset, both response latencies, all 1024 words in the original Icarus model and checked Icarus/Verilator adapter, invalid/X rejection, library-mapped simulation and five-corner standalone PPA |
| Recovery | 29 RTL scenarios with randomized SRAM, CRC and bounds, blank/corrupt Flash, GPIO0 hold boundary, partial magic timeouts, UART framing faults at each magic byte and complete packets at different polling phases, queued suffixes including a 48 ms gap and an embedded packet, retry, data and BSS initialization |
| Actual interconnect | Three seeds, SRAM scoreboard, ROM/SRAM/peripheral I/D competition, byte writes, held responses, warm reset, external I²C state, Flash aborts |
| Negative controls | Wrong response owner, broken backpressure, missing BSS initialization |
| Applications | Full peripheral/interrupt/reboot program and reference-checked SRAM/Flash, branch, memory, multiply, divide and IRQ workloads |
| Mapped system | Exact RTL/vendor-SRAM/gate port traces at 6 and 7 ns Flash delays, CDG four-state checks and nine RTL/mapped recovery comparisons including both GPIO0 boundaries, partial magic, shifted continuous framing errors and a queued embedded packet |
| Implementation | 32 real SRAM macros, one website-generated ROM macro, 19 CDG pads, constraint audit, physical netlist equivalence and injected failures, estimated-RC connection coverage |
| Routed internal SoC | No missing signal nets, zero supported LEF-rule DRC, nonnegative setup/hold and no electrical violations in all five 100 MHz library views, propagated SYS/SPI launch and capture checks |

Recovery simulations run up to eight independent cases at a time in the same
bounded stage. The audit requires the exact RTL and gate case sets and checks
both send buffers, Flash contents, complete UART responses, first output cycle,
completion cycle and retry counts. The gate subset is listed in the
[acceptance report](../backend/ics55_main/RESULTS.md).

The audit replays the three compiled program configurations with a port
sampler inserted into a generated copy of `sim/rv32/main.cpp`. Only the
testbench path and build directory change. The original HDL, model headers,
timing options, compiler and firmware are checked against their manifests.
Each `audit/program/<profile>/Vrv32_soc.<delay_ps>.pins` file records five
bytes per half cycle, starting at cycle zero. The samples follow the final
edge evaluation and precede any scheduled intra-cycle memory events. GPIO
input, output and enable occupy the first three bytes. From least significant
bit, byte four carries clock, reset, fault, UART RX/TX and SPI CS/SCK/MOSI.
Byte five carries SPI MISO, I²C SCL/SDA inputs and SCL/SDA releases.
All three traces must match byte for byte at each delay, with both clock
phases present through the reported final cycle. This checks external digital
behavior at the internal SoC boundary. It excludes internal state and
intra-cycle glitches.

For each required corner, `audit/spi_clock/` reloads the final ODB, the same
estimated SPEF and the canonical 10 ns timing inputs. Six expanded paths
check MISO, MOSI and CS setup/hold, including propagation from SYS, clock
edge selection, uncertainty and external delays. Missing paths, STA-1062
on this reload or negative slack fail the audit.

The standalone ROM PPA report retains prelayout electrical violations. The
physical flow repairs the integrated design with CTS and load buffering; it
must pass its own post-route checks. TT frequency exploration is reported
separately from the required five-corner 100 MHz target.

After all three stages pass, the [optional ICS55 layout screen](../backend/ics55_main/drc/README.md)
can check a separate candidate with tighter via spacing, row taps and fillers,
and GDS metal fill. It stores results in the same run directory under `drc/`.
An open density-gradient finding remains visible and causes the screen to return
a nonzero exit code. The mainline audit covers the internal signal route and
estimated timing. Foundry physical verification remains a separate step.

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

Final audit reconstructs the ordered commands, checks log paths and exit
codes, and revalidates compiled binaries, source/model and tool digests,
packed images and every recorded child artifact. It compares backend evidence
with the previous stage audit and checks the executed timing scripts,
libraries, ODB, SDC and SPEF. The five required library corners at 100 MHz
are fixed by `backend/ics55_main/acceptance.py`. The audit records the hashes
of the functional and backend stage records and checks them again on exit.
