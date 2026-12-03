.DEFAULT_GOAL := run

VERILATOR ?= verilator
# Override CROSS_COMPILE when the toolchain prefix is not on PATH.
CROSS_COMPILE ?= riscv64-unknown-elf-
UART_DIV ?= 432
SPI_VARIANT ?= fast
JOBS ?= 2
BUILD := build
OBJ := $(BUILD)/obj_dir_$(SPI_VARIANT)
SIM := $(OBJ)/Vminidemo
CONSOLE_OBJ := $(BUILD)/console_obj_$(SPI_VARIANT)
CONSOLE_SIM := $(CONSOLE_OBJ)/Vminidemo
CONSOLE_GATE_SIM := $(BUILD)/console_gate_obj/Vminidemo
CONSOLE_HALF_PS ?= 10000
ifeq ($(SPI_VARIANT),fast)
SPI_DIR := rtl/spi_fast
SPI_RTL := $(SPI_DIR)/spi_flash.v
else ifeq ($(SPI_VARIANT),legacy)
SPI_DIR := rtl/vendor/old_ip/spi/rtl
SPI_RTL := $(SPI_DIR)/spi_defines.v $(SPI_DIR)/spi_clgen.v \
           $(SPI_DIR)/spi_shift.v $(SPI_DIR)/spi_top.v $(SPI_DIR)/spi_flash.v
else
$(error Unsupported SPI_VARIANT '$(SPI_VARIANT)' (choose fast or legacy))
endif
UART_DIR := ip/uart/rtl
UART_RTL := $(filter-out $(UART_DIR)/uart_defines.v,$(sort $(wildcard $(UART_DIR)/*.v)))
RTL := rtl/vendor/ysyx_25010028.v $(SPI_RTL) $(UART_RTL) rtl/minidemo.sv
HEADERS := $(UART_DIR)/uart_defines.v rtl/include/soc_define.sv sim/spi_flash_model.h
VFLAGS := --top-module minidemo --timescale-override 1ns/1ps --no-timing --assert --trace \
          -Irtl/include -I$(UART_DIR) -I$(SPI_DIR) \
          -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM \
          -Wno-EOFNEWLINE sim/vendor.vlt sim/local.vlt

.PHONY: all run hello console console-build console-demo console-test console-gate-test test soc-test soc-gate-test spi-test strict-test acceptance-test trace lint clean FORCE
all: $(SIM) $(BUILD)/hello.bin

$(BUILD):
	mkdir -p $@

# Track parameter changes so RTL and the serial decoder are always in sync.
$(BUILD)/config: FORCE | $(BUILD)
	@printf '%s\n' 'UART_DIV=$(UART_DIV)' 'SPI_VARIANT=$(SPI_VARIANT)' 'VERILATOR=$(VERILATOR)' 'CROSS_COMPILE=$(CROSS_COMPILE)' > $@.tmp
	@cmp -s $@.tmp $@ && rm $@.tmp || mv $@.tmp $@

$(BUILD)/hello.elf: sw/hello.S sw/link.ld $(BUILD)/config
	$(CROSS_COMPILE)gcc -march=rv32e -mabi=ilp32e -nostdlib -nostartfiles \
	    -DUART_CLKS_PER_BIT=$(UART_DIV) \
	    -Wl,--no-relax,-T,sw/link.ld,-Map,$(BUILD)/hello.map -o $@ $<
	$(CROSS_COMPILE)objdump -d -s $@ > $(BUILD)/hello.dis

$(BUILD)/hello.bin: $(BUILD)/hello.elf
	$(CROSS_COMPILE)objcopy -O binary $< $@

$(SIM): $(RTL) $(HEADERS) sim/main.cpp sim/vendor.vlt sim/local.vlt Makefile $(BUILD)/config
	$(VERILATOR) --cc --exe --build -j $(JOBS) $(VFLAGS) \
	    --Mdir $(OBJ) -CFLAGS '-std=c++17 -DUART_CLKS_PER_BIT=$(UART_DIV)' \
	    $(RTL) $(abspath sim/main.cpp)

hello: all
	$(SIM) --flash $(BUILD)/hello.bin $(SIM_ARGS)

run: console

$(BUILD)/console/config: FORCE | $(BUILD)
ifneq ($(SPI_VARIANT),fast)
	$(error Console firmware requires SPI_VARIANT=fast; use make hello for legacy Flash)
endif
	mkdir -p $(dir $@)
	@printf '%s\n' 'UART_DIV=$(UART_DIV)' 'SPI_VARIANT=$(SPI_VARIANT)' 'VERILATOR=$(VERILATOR)' 'CROSS_COMPILE=$(CROSS_COMPILE)' > $@.tmp
	@cmp -s $@.tmp $@ && rm $@.tmp || mv $@.tmp $@

$(BUILD)/console/console_tables.inc: sw/console_tables.py $(BUILD)/console/config
	python3 $< $@ --uart-div $(UART_DIV)

$(BUILD)/console.elf: sw/console.S sw/console.ld $(BUILD)/console/console_tables.inc
	$(CROSS_COMPILE)gcc -march=rv32e -mabi=ilp32e -nostdlib -nostartfiles \
	    -I$(BUILD)/console -DUART_CLKS_PER_BIT=$(UART_DIV) \
	    -Wl,--no-relax,-T,sw/console.ld,-Map,$(BUILD)/console.map -o $@ $<
	$(CROSS_COMPILE)objdump -d -M no-aliases $@ > $(BUILD)/console.dis

$(BUILD)/console.bin: $(BUILD)/console.elf sw/check_console.py
	$(CROSS_COMPILE)objcopy -O binary $< $@
	python3 sw/check_console.py $< $@

$(CONSOLE_SIM): $(RTL) $(HEADERS) sim/console_main.cpp sim/vendor.vlt sim/local.vlt eval/soc_compare/sim/spi_flash_model.h Makefile $(BUILD)/console/config
	$(VERILATOR) --cc --exe --build -j $(JOBS) $(VFLAGS) \
	    --Mdir $(CONSOLE_OBJ) -CFLAGS '-std=c++17 -DUART_CLKS_PER_BIT=$(UART_DIV)' \
	    $(RTL) $(abspath sim/console_main.cpp)

$(CONSOLE_GATE_SIM): backend/out/repaired/minidemo.v build/vendor_flash/cx55_functional.v sim/console_main.cpp eval/soc_compare/sim/spi_flash_model.h Makefile $(BUILD)/console/config
	$(VERILATOR) --cc --exe --build -j $(JOBS) $(VFLAGS) -Wno-UNOPTFLAT \
	    --Mdir $(BUILD)/console_gate_obj -CFLAGS '-std=c++17 -DUART_CLKS_PER_BIT=$(UART_DIV)' -MAKEFLAGS 'OPT_FAST=-O3' \
	    backend/out/repaired/minidemo.v build/vendor_flash/cx55_functional.v $(abspath sim/console_main.cpp)

console-build: $(CONSOLE_SIM) $(BUILD)/console.bin

console: console-build
	$(CONSOLE_SIM) --flash $(BUILD)/console.bin --half-period-ps $(CONSOLE_HALF_PS) $(SIM_ARGS)

console-demo: console-build
	python3 sim/console_test.py --sim $(CONSOLE_SIM) --uart-div $(UART_DIV) --half-ps $(CONSOLE_HALF_PS) --demo

console-test: console-build
	python3 sim/console_test.py --sim $(CONSOLE_SIM) --uart-div $(UART_DIV) --half-ps $(CONSOLE_HALF_PS)

console-gate-test: $(CONSOLE_GATE_SIM) $(BUILD)/console.bin
	python3 sim/console_test.py --sim $(CONSOLE_GATE_SIM) --uart-div $(UART_DIV) --half-ps $(CONSOLE_HALF_PS) --gate

test: all
	sha256sum -c rtl/vendor/SHA256SUMS
	MINIDEMO_SIM=$(SIM) python3 sim/check.py

soc-test:
	python3 sim/soc_test.py

# Run python3 backend/evaluate.py first to build and audit the current netlist.
soc-gate-test:
	python3 sim/soc_test.py --gate

$(BUILD)/spi_unit_$(SPI_VARIANT)/Vspi_flash: $(SPI_RTL) $(HEADERS) sim/spi_unit.cpp Makefile
	$(VERILATOR) --cc --exe --build -j $(JOBS) --top-module spi_flash \
	    --timescale-override 1ns/1ps --no-timing --assert \
	    -Irtl/include -I$(SPI_DIR) -Gflash_addr_end=1090519039 sim/vendor.vlt \
	    --Mdir $(BUILD)/spi_unit_$(SPI_VARIANT) -CFLAGS '-std=c++17' \
	    $(SPI_RTL) $(abspath sim/spi_unit.cpp)

spi-test: $(BUILD)/spi_unit_$(SPI_VARIANT)/Vspi_flash
	$< $(SPI_TEST_ARGS)

# Generate the mapped netlist first: python3 eval/yosys/fast/evaluate.py
strict-test:
	$(MAKE) test spi-test SPI_VARIANT=legacy
	$(MAKE) test spi-test lint SPI_VARIANT=fast
	python3 sim/spi_regression.py
	python3 sim/vendor_regression.py
	yosys -Q -T -s eval/yosys/fast/check_buffer_equivalence.ys > eval/yosys/out/fast_read_io/equivalence.log
	python3 eval/yosys/fast/report.py

# Full current acceptance, including arbitrary-phase reset and SDF envelopes.
acceptance-test:
	python3 sim/acceptance/all.py

trace: all
	$(SIM) --flash $(BUILD)/hello.bin --trace $(BUILD)/wave.vcd $(SIM_ARGS)

lint:
	$(VERILATOR) --lint-only -Wall $(VFLAGS) $(RTL)

clean:
	rm -rf $(BUILD)

include sim/asic/Makefile
include sim/rv32/Makefile

.PHONY: i2c-test i2c-acceptance
i2c-test:
	$(MAKE) -C ip/i2c test
i2c-acceptance:
	$(MAKE) -C ip/i2c acceptance
