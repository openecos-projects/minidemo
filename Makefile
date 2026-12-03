.DEFAULT_GOAL := run

VERILATOR ?= verilator
CROSS_COMPILE ?= riscv64-unknown-elf-
UART_DIV ?= 432
CONSOLE_HALF_PS ?= 10000
JOBS ?= 2
BUILD := build
SIM := $(BUILD)/obj_dir/Vminidemo
CONSOLE_SIM := $(BUILD)/console_obj/Vminidemo
RTL_DEPS := rtl/filelist.f rtl/minidemo.sv $(wildcard rtl/include/*.sv rtl/vendor/*.v \
            rtl/vendor/old_ip/spi/rtl/*.v rtl/vendor/old_ip/uart/rtl/*.v \
            rtl/vendor/old_ip/uart/rtl/uart16550/*.v)
VFLAGS := --top-module minidemo --timescale-override 1ns/1ps --no-timing --assert --trace \
          -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM -Wno-EOFNEWLINE \
          sim/vendor.vlt -f rtl/filelist.f

.PHONY: all run hello console console-build console-demo console-test test soc-test check-vendor trace lint clean FORCE
all: $(SIM) $(BUILD)/hello.bin

$(BUILD):
	mkdir -p $@

$(BUILD)/config: FORCE | $(BUILD)
	@printf '%s\n' 'UART_DIV=$(UART_DIV)' 'VERILATOR=$(VERILATOR)' 'CROSS_COMPILE=$(CROSS_COMPILE)' > $@.tmp
	@cmp -s $@.tmp $@ && rm $@.tmp || mv $@.tmp $@

$(BUILD)/hello.elf: sw/hello.S sw/link.ld $(BUILD)/config
	$(CROSS_COMPILE)gcc -march=rv32e -mabi=ilp32e -nostdlib -nostartfiles \
	    -DUART_CLKS_PER_BIT=$(UART_DIV) \
	    -Wl,--no-relax,-T,sw/link.ld,-Map,$(BUILD)/hello.map -o $@ $<
	$(CROSS_COMPILE)objdump -d -s $@ > $(BUILD)/hello.dis

$(BUILD)/hello.bin: $(BUILD)/hello.elf
	$(CROSS_COMPILE)objcopy -O binary $< $@

$(SIM): $(RTL_DEPS) sim/main.cpp sim/spi_flash_model.h sim/vendor.vlt Makefile $(BUILD)/config
	$(VERILATOR) --cc --exe --build -j $(JOBS) $(VFLAGS) \
	    --Mdir $(BUILD)/obj_dir -CFLAGS '-std=c++17 -DUART_CLKS_PER_BIT=$(UART_DIV)' \
	    $(abspath sim/main.cpp)

hello: all
	$(SIM) --flash $(BUILD)/hello.bin $(SIM_ARGS)

run: console

$(BUILD)/console/console_tables.inc: sw/console_tables.py $(BUILD)/config
	python3 $< $@ --uart-div $(UART_DIV)

$(BUILD)/console.elf: sw/console.S sw/console.ld $(BUILD)/console/console_tables.inc
	$(CROSS_COMPILE)gcc -march=rv32e -mabi=ilp32e -nostdlib -nostartfiles \
	    -I$(BUILD)/console -DUART_CLKS_PER_BIT=$(UART_DIV) \
	    -Wl,--no-relax,-T,sw/console.ld,-Map,$(BUILD)/console.map -o $@ $<
	$(CROSS_COMPILE)objdump -d -M no-aliases $@ > $(BUILD)/console.dis

$(BUILD)/console.bin: $(BUILD)/console.elf sw/check_console.py
	$(CROSS_COMPILE)objcopy -O binary $< $@
	python3 sw/check_console.py $< $@

$(CONSOLE_SIM): $(RTL_DEPS) sim/console_main.cpp sim/spi_flash_model.h sim/vendor.vlt Makefile $(BUILD)/config
	$(VERILATOR) --cc --exe --build -j $(JOBS) $(VFLAGS) \
	    --Mdir $(BUILD)/console_obj -CFLAGS '-std=c++17 -DUART_CLKS_PER_BIT=$(UART_DIV)' \
	    $(abspath sim/console_main.cpp)

console-build: $(CONSOLE_SIM) $(BUILD)/console.bin

console: console-build
	$(CONSOLE_SIM) --flash $(BUILD)/console.bin --half-period-ps $(CONSOLE_HALF_PS) $(SIM_ARGS)

console-demo: console-build
	python3 sim/console_test.py --sim $(CONSOLE_SIM) --uart-div $(UART_DIV) --half-ps $(CONSOLE_HALF_PS) --demo

console-test: console-build
	python3 sim/console_test.py --sim $(CONSOLE_SIM) --uart-div $(UART_DIV) --half-ps $(CONSOLE_HALF_PS)

check-vendor:
	sha256sum -c rtl/vendor/SHA256SUMS

test: all check-vendor
	MINIDEMO_SIM=$(SIM) python3 sim/check.py

soc-test:
	python3 sim/soc_test.py

trace: all
	$(SIM) --flash $(BUILD)/hello.bin --trace $(BUILD)/wave.vcd $(SIM_ARGS)

lint:
	$(VERILATOR) --lint-only -Wall $(VFLAGS)

clean:
	rm -rf $(BUILD)
