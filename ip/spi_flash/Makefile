PYTHON ?= python3
VERILATOR ?= verilator
.PHONY: test lint driver-test synth acceptance
# No PDK or vendor model required for this independent protocol regression.
test: lint driver-test
	$(PYTHON) sim/run.py --generic-only
	$(PYTHON) sim/boundaries.py
lint:
	$(VERILATOR) --lint-only -Wall --top-module spi_flash_ip -f files.f
	$(CC) -std=c11 -Wall -Wextra -Werror -pedantic -fsyntax-only sw/spi_flash_ip.c
driver-test:
	$(PYTHON) sim/driver_test.py
synth:
	$(PYTHON) sim/synth.py
acceptance: lint driver-test synth
	$(PYTHON) sim/core_limit.py
	$(PYTHON) sim/run.py --gate
	$(PYTHON) sim/boundaries.py
	$(PYTHON) sim/reset_boundaries.py
	$(PYTHON) sim/performance.py
	$(PYTHON) sim/equivalence.py
	$(PYTHON) sim/report.py
	$(PYTHON) sim/manifest.py
