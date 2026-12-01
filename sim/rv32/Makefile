RV32_OUT := $(abspath build/rv32_soc)
RV32_FLAGS := --top-module rv32_soc --timescale-override 1ns/1ps --no-timing --assert \
    -Wall -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM -Wno-EOFNEWLINE \
    sim/vendor.vlt sim/local.vlt sim/rv32/local.vlt
RV32_RTL := $(wildcard ip/rv32_core/rtl/*.sv) ip/sram/rtl/cx55_sram.sv \
    $(wildcard ip/uart/rtl/*.v) rtl/spi_fast/spi_flash.v \
    rtl/rv32_bus_arb.sv rtl/rv32_peripherals.sv rtl/rv32_soc.sv

.PHONY: rv32-test rv32-lint
$(RV32_OUT):
	mkdir -p $@

$(RV32_OUT)/firmware.elf: sw/rv32/start.S sw/rv32/main.c sw/rv32/link.ld | $(RV32_OUT)
	$(CROSS_COMPILE)gcc -march=rv32i -mabi=ilp32 -O2 -ffreestanding -fno-builtin \
	    -msmall-data-limit=0 -nostdlib -nostartfiles -Wl,--no-relax,-T,sw/rv32/link.ld,-Map,$(RV32_OUT)/firmware.map \
	    sw/rv32/start.S sw/rv32/main.c -lgcc -o $@
	$(CROSS_COMPILE)objdump -d -M no-aliases $@ > $(RV32_OUT)/firmware.dis

$(RV32_OUT)/firmware.bin: $(RV32_OUT)/firmware.elf
	$(CROSS_COMPILE)objcopy -O binary $< $@

$(RV32_OUT)/obj/Vrv32_soc: $(RV32_RTL) sim/rv32/main.cpp sim/rv32/local.vlt \
        rtl/rv32_soc.f rtl/rv32_core.f ip/sram/sim/cx55_sram_model.sv sim/spi_flash_model.h | $(RV32_OUT)
	$(VERILATOR) --cc --exe --build -j $(JOBS) $(RV32_FLAGS) "-GSRAM_SIM_MODEL=1'b1" \
	    --Mdir $(RV32_OUT)/obj -CFLAGS '-std=c++17' -f rtl/rv32_soc.f \
	    ip/sram/sim/cx55_sram_model.sv $(abspath sim/rv32/main.cpp) > $(RV32_OUT)/build.log 2>&1

rv32-test: $(RV32_OUT)/firmware.bin $(RV32_OUT)/obj/Vrv32_soc
	$(RV32_OUT)/obj/Vrv32_soc $(RV32_OUT)/firmware.bin 6000
	$(RV32_OUT)/obj/Vrv32_soc $(RV32_OUT)/firmware.bin 7000

rv32-lint:
	$(VERILATOR) --lint-only $(RV32_FLAGS) "-GSRAM_SIM_MODEL=1'b1" -f rtl/rv32_soc.f ip/sram/sim/cx55_sram_model.sv
