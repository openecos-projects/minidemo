ROOT := $(abspath ../..)
OUT := $(ROOT)/build/rv32_core
VERILATOR ?= verilator
JOBS ?= 4

.PHONY: fetch-test core-build core-test lint
SPIKE_BUILD := $(ROOT)/build/spike-build
SPIKE_SRC := $(ROOT)/build/tools-src/spike
SPIKE_INCLUDES := -iquote $(SPIKE_BUILD) -iquote $(SPIKE_SRC)/riscv -iquote $(SPIKE_SRC)/fesvr -iquote $(SPIKE_SRC)/softfloat
SPIKE_LIBS := -Wl,--start-group $(SPIKE_BUILD)/libriscv.a $(SPIKE_BUILD)/libdisasm.a $(SPIKE_BUILD)/libsoftfloat.a $(SPIKE_BUILD)/libfesvr.a $(SPIKE_BUILD)/libfdt.a -Wl,--end-group -lpthread -ldl

core-build:
	mkdir -p $(OUT)
	$(VERILATOR) --cc --exe --build -j $(JOBS) --assert -Wall --top-module rv32_core \
	    -MAKEFLAGS 'CXX=/usr/bin/g++ LINK=/usr/bin/g++' \
	    -GRESET_PC=2147483648 --Mdir $(OUT)/core -CFLAGS '-std=c++20 $(SPIKE_INCLUDES)' \
	    -LDFLAGS '$(SPIKE_LIBS)' rtl/*.sv $(CURDIR)/sim/core_test.cpp > $(OUT)/core_build.log 2>&1

core-test: core-build
	cd $(ROOT) && python3 ip/rv32_core/sim/programs.py
	cd $(ROOT) && python3 ip/rv32_core/sim/run.py
fetch-test:
	mkdir -p $(OUT)
	$(VERILATOR) --cc --exe --build -j $(JOBS) --assert -Wall --top-module rv32_fetch \
	    --Mdir $(OUT)/fetch -CFLAGS '-std=c++17' rtl/rv32_fetch.sv \
	    $(CURDIR)/sim/fetch_test.cpp > $(OUT)/fetch_build.log 2>&1
	$(OUT)/fetch/Vrv32_fetch

lint:
	$(VERILATOR) --lint-only --assert -Wall --top-module rv32_core rtl/*.sv
	$(VERILATOR) --lint-only -Wall --top-module rv32_decode rtl/rv32_decode.sv
	$(VERILATOR) --lint-only -Wall --top-module rv32_alu rtl/rv32_alu.sv rtl/rv32_add32.sv
	$(VERILATOR) --lint-only -Wall --top-module rv32_regfile rtl/rv32_regfile.sv
	$(VERILATOR) --lint-only -Wall --top-module rv32_fetch rtl/rv32_fetch.sv
