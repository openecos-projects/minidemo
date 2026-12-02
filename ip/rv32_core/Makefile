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
	python3 sim/build_manifest.py capture
	$(VERILATOR) --cc --exe --build -j $(JOBS) --assert -Wall --top-module rv32_core \
	    -MAKEFLAGS 'CXX=/usr/bin/g++ LINK=/usr/bin/g++' \
	    -GRESET_PC=2147483648 --Mdir $(OUT)/core -CFLAGS '-std=c++20 $(SPIKE_INCLUDES)' \
	    -LDFLAGS '$(SPIKE_LIBS)' rtl/*.sv $(CURDIR)/sim/core_test.cpp > $(OUT)/core_build.log 2>&1
	python3 sim/build_manifest.py finish

core-test: core-build
	cd $(ROOT) && python3 ip/rv32_core/sim/programs.py
	cd $(ROOT) && python3 ip/rv32_core/sim/run.py
fetch-test:
	mkdir -p $(OUT)
	$(VERILATOR) --cc --exe --build -j $(JOBS) --assert -Wall --top-module rv32_fetch \
	    --Mdir $(OUT)/fetch -CFLAGS '-std=c++17' rtl/rv32_fetch.sv \
	    $(CURDIR)/sim/fetch_test.cpp > $(OUT)/fetch_build.log 2>&1
	$(OUT)/fetch/Vrv32_fetch

decompress-test:
	mkdir -p $(OUT)
	$(VERILATOR) --cc --exe --build -j $(JOBS) --assert -Wall --top-module rv32_decompress \
	    -MAKEFLAGS 'CXX=/usr/bin/g++ LINK=/usr/bin/g++' \
	    --Mdir $(OUT)/decompress -CFLAGS '-std=c++20 $(SPIKE_INCLUDES)' \
	    -LDFLAGS '$(SPIKE_LIBS)' rtl/rv32_decompress.sv $(CURDIR)/sim/decompress_test.cpp > $(OUT)/decompress_build.log 2>&1
	$(OUT)/decompress/Vrv32_decompress

align-test:
	mkdir -p $(OUT)
	$(VERILATOR) --cc --exe --build -j $(JOBS) --assert -Wall --top-module rv32_align \
	    --Mdir $(OUT)/align -CFLAGS '-std=c++17' rtl/rv32_align.sv rtl/rv32_decompress.sv \
	    $(CURDIR)/sim/align_test.cpp > $(OUT)/align_build.log 2>&1
	$(OUT)/align/Vrv32_align

muldiv-test:
	mkdir -p $(OUT)
	$(VERILATOR) --cc --exe --build -j $(JOBS) --assert -Wall --top-module rv32_muldiv \
	    --Mdir $(OUT)/muldiv -CFLAGS '-std=c++17' rtl/rv32_muldiv.sv rtl/rv32_booth_wallace.sv \
	    rtl/rv32_srt4.sv rtl/rv32_srt_step.sv rtl/rv32_add32.sv rtl/rv32_add36.sv rtl/rv32_add64.sv \
	    $(CURDIR)/sim/muldiv_test.cpp > $(OUT)/muldiv_build.log 2>&1
	$(OUT)/muldiv/Vrv32_muldiv

arch-test:
	mkdir -p $(OUT)/arch
	python3 sim/build_manifest.py capture arch
	$(VERILATOR) --cc --exe --build -j $(JOBS) --assert -Wall --top-module rv32_core \
	    -GRESET_PC=2147483648 --Mdir $(OUT)/arch -CFLAGS '-std=c++17' \
	    rtl/*.sv $(CURDIR)/sim/arch_test.cpp > $(OUT)/arch_build.log 2>&1
	python3 sim/build_manifest.py finish arch
	cd $(ROOT) && python3 ip/rv32_core/sim/run_arch.py

lint:
	$(VERILATOR) --lint-only --assert -Wall --top-module rv32_core rtl/*.sv
	$(VERILATOR) --lint-only -Wall --top-module rv32_decode rtl/rv32_decode.sv
	$(VERILATOR) --lint-only -Wall --top-module rv32_alu rtl/rv32_alu.sv rtl/rv32_add32.sv
	$(VERILATOR) --lint-only -Wall --top-module rv32_regfile rtl/rv32_regfile.sv
	$(VERILATOR) --lint-only -Wall --top-module rv32_fetch rtl/rv32_fetch.sv

csr-test:
	mkdir -p $(OUT)
	$(VERILATOR) --cc --exe --build -j $(JOBS) --assert -Wall --top-module rv32_csr \
	    --Mdir $(OUT)/csr -CFLAGS '-std=c++17' rtl/rv32_csr.sv rtl/rv32_counter64.sv \
	    $(CURDIR)/sim/csr_test.cpp > $(OUT)/csr_build.log 2>&1
	$(OUT)/csr/Vrv32_csr

muldiv-gate-test:
	python3 sim/gate_muldiv.py

arch-gate-test:
	python3 sim/gate_arch.py

core-gate-test: arch-gate-test
	python3 sim/gate_core.py

fetch-gate-test:
	python3 sim/gate_fetch.py

.PHONY: csr-gate-test csr-formal csr-audit fetch-audit
csr-gate-test:
	python3 sim/gate_csr.py
csr-formal:
	python3 formal/counter.py
	python3 formal/csr_equiv.py
csr-audit:
	python3 formal/csr_audit.py
fetch-audit:
	python3 formal/fetch_audit.py
