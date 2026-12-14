RV32_OUT := $(abspath build/rv32_soc)
RV32_FLAGS := --top-module rv32_soc --timescale-override 1ns/1ps --no-timing --assert \
    -Wall -Wno-DECLFILENAME -Wno-UNUSEDSIGNAL -Wno-UNUSEDPARAM -Wno-EOFNEWLINE \
    sim/vendor.vlt sim/local.vlt sim/rv32/local.vlt
RV32_RTL := $(wildcard ip/rv32_core/rtl/*.sv) $(wildcard ip/i2c/rtl/*.sv) $(wildcard ip/plic/rtl/*.sv) $(wildcard ip/gpio/rtl/*.sv) $(wildcard ip/timer/rtl/*.sv ip/pwm/rtl/*.sv ip/wdg/rtl/*.sv) ip/sram/rtl/cx55_sram.sv \
    $(wildcard ip/uart/rtl/*.v) ip/spi_fast/rtl/spi_flash.v \
    rtl/rv32_bus_arb.sv rtl/rv32_mtime.sv rtl/rv32_peripherals.sv rtl/rv32_soc.sv ip/i2c/rtl/i2c_define.svh

.PHONY: rv32-test rv32-lint rv32-build-test
rv32-build-test:
	python3 sim/rv32/build_test.py
.PHONY: rv32-timer-test rv32-timer-gate-test rv32-peripheral-formal rv32-peripheral-audit
rv32-timer-test:
	python3 sim/rv32/timer_test.py

rv32-timer-gate-test:
	python3 sim/rv32/timer_test.py --gate

rv32-peripheral-formal:
	python3 sim/rv32/timer_formal.py
	python3 sim/rv32/peripheral_formal.py

rv32-peripheral-audit:
	python3 sim/rv32/peripheral_audit.py

$(RV32_OUT):
	mkdir -p $@

$(RV32_OUT)/muldiv_vectors.h: sim/rv32/muldiv_vectors.py | $(RV32_OUT)
	python3 $< $@

$(RV32_OUT)/firmware.elf: FORCE sw/rv32/start.S sw/rv32/main.c sw/rv32/link.ld $(RV32_OUT)/muldiv_vectors.h sim/rv32/Makefile | $(RV32_OUT)
	python3 sim/rv32/build.py --profile firmware --binary "$@" -- $(CROSS_COMPILE)gcc -march=rv32imc -mabi=ilp32 -O2 -ffreestanding -fno-builtin -I$(RV32_OUT) \
	    -msmall-data-limit=0 -nostdlib -nostartfiles -Wl,--no-relax,-T,sw/rv32/link.ld,-Map,$(RV32_OUT)/firmware.map \
	    sw/rv32/start.S sw/rv32/main.c -lgcc -o $@
	$(CROSS_COMPILE)objdump -d -M no-aliases $@ > $(RV32_OUT)/firmware.dis

$(RV32_OUT)/firmware.bin: FORCE $(RV32_OUT)/firmware.elf ip/bootrom/tools/image.py
	rm -f "$@.manifest.json"
	python3 ip/bootrom/tools/image.py pack-elf $(RV32_OUT)/firmware.elf --out $@ || { rm -f "$@.manifest.json"; exit 1; }

$(RV32_OUT)/obj/Vrv32_soc: FORCE $(RV32_RTL) sim/rv32/main.cpp ip/i2c/sim/i2c_bus.h sim/rv32/local.vlt \
        rtl/rv32_soc.f rtl/rv32_core.f ip/sram/sim/cx55_sram_model.sv sim/spi_flash_model.h | $(RV32_OUT)
	python3 sim/rv32/build.py --profile rtl --binary "$@" -- $(VERILATOR) --cc --exe --build -j $(JOBS) $(RV32_FLAGS) "-GSRAM_SIM_MODEL=1'b1" \
	    --Mdir $(RV32_OUT)/obj -CFLAGS '-std=c++17' -f rtl/rv32_soc.f \
	    ip/sram/sim/cx55_sram_model.sv $(abspath sim/rv32/main.cpp)

rv32-test: $(RV32_OUT)/firmware.bin $(RV32_OUT)/obj/Vrv32_soc
	$(RV32_OUT)/obj/Vrv32_soc $(RV32_OUT)/firmware.bin 6000
	$(RV32_OUT)/obj/Vrv32_soc $(RV32_OUT)/firmware.bin 7000

rv32-lint:
	$(VERILATOR) --lint-only $(RV32_FLAGS) "-GSRAM_SIM_MODEL=1'b1" -f rtl/rv32_soc.f ip/sram/sim/cx55_sram_model.sv

RV32_VENDOR_SRAM := lib/sram/ics55_ecos_sram_512x32_m4_vt2_ports/ics55_ecos_sram_512x32_m4_vt2_ports.v
$(RV32_OUT)/vendor/Vrv32_soc: FORCE $(RV32_RTL) $(RV32_VENDOR_SRAM) sim/rv32/main.cpp ip/i2c/sim/i2c_bus.h sim/rv32/sram_vendor.vlt | $(RV32_OUT)
	python3 sim/rv32/build.py --profile vendor --binary "$@" -- $(VERILATOR) --cc --exe --build -j $(JOBS) \
	    $(filter-out --no-timing --timescale-override 1ns/1ps,$(RV32_FLAGS)) \
	    --timing --timescale 1ns/1ps -DTX_TIMING_UNIT sim/rv32/sram_vendor.vlt \
	    -MAKEFLAGS 'CXX=/usr/bin/g++ LINK=/usr/bin/g++' \
	    --Mdir $(RV32_OUT)/vendor -CFLAGS '-std=c++20 -DECOS_TIMED_SRAM' \
	    -f rtl/rv32_soc.f $(RV32_VENDOR_SRAM) $(abspath sim/rv32/main.cpp)

rv32-vendor-test: $(RV32_OUT)/firmware.bin $(RV32_OUT)/vendor/Vrv32_soc
	$(RV32_OUT)/vendor/Vrv32_soc $(RV32_OUT)/firmware.bin 6000 > $(RV32_OUT)/vendor_test.log 2>&1
	python3 -c "from pathlib import Path; s=Path('$(RV32_OUT)/vendor_test.log').read_text(); assert 'SOC_RV32_PASS' in s and 'Error_Message' not in s and 'Warning_Message' not in s; print(s)"

$(RV32_OUT)/chip/Vrv32_asic_test: FORCE $(RV32_RTL) rtl/rv32_asic_top.sv rtl/i2c_pad.sv rtl/gpio_pad.sv sim/rv32/chip_test_top.sv rtl/rv32_chip.f lib/tc_io.sv \
        sim/asic/cdg_functional.v sim/asic/lint.vlt sim/rv32/main.cpp ip/i2c/sim/i2c_bus.h | $(RV32_OUT)
	python3 sim/rv32/build.py --profile chip --binary "$@" -- $(VERILATOR) --cc --exe --build -j $(JOBS) $(RV32_FLAGS) --top-module rv32_asic_test \
	    "-GSRAM_SIM_MODEL=1'b1" sim/asic/lint.vlt \
	    --Mdir $(RV32_OUT)/chip -CFLAGS '-std=c++17 -DECOS_CHIP' \
	    -f rtl/rv32_chip.f sim/rv32/chip_test_top.sv sim/asic/cdg_functional.v ip/sram/sim/cx55_sram_model.sv \
	    $(abspath sim/rv32/main.cpp)

rv32-chip-test: $(RV32_OUT)/firmware.bin $(RV32_OUT)/chip/Vrv32_asic_test
	$(RV32_OUT)/chip/Vrv32_asic_test $(RV32_OUT)/firmware.bin 7000

.PHONY: rv32-flash-test rv32-flash-formal rv32-flash-audit
rv32-flash-test:
	python3 ip/spi_fast/sim/run.py
	python3 ip/spi_fast/sim/unit.py
rv32-flash-formal:
	python3 ip/spi_fast/formal/run.py
rv32-flash-audit:
	python3 ip/spi_fast/sim/audit.py
