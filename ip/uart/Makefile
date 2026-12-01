PYTHON ?= python3
VERILATOR ?= verilator
.PHONY: lint test synth baseline acceptance verify
lint:
	$(PYTHON) sim/lint.py
test: lint
	$(PYTHON) sim/run.py
	$(PYTHON) sim/fifo_test.py
	$(PYTHON) sim/divisor_test.py
baseline:
	$(PYTHON) sim/synth.py --variant baseline --periods 10,5,4,3.333334,3,2.5
synth:
	$(PYTHON) sim/synth.py --variant optimized --periods 10,5,4,3.333334,3,2.5
acceptance: lint baseline synth
	$(MAKE) verify
verify:
	$(PYTHON) sim/run.py
	$(PYTHON) sim/run.py --half-ps 1667
	$(PYTHON) sim/run.py --big-endian
	$(PYTHON) sim/run.py --gate --half-ps 1667
	$(PYTHON) sim/run.py --gate --half-ps 1334
	$(PYTHON) sim/run.py --baseline --focus
	$(PYTHON) sim/run.py --baseline --overflow
	$(PYTHON) sim/run.py --fault 1
	$(PYTHON) sim/run.py --fault 2
	$(PYTHON) sim/run.py --fault 3
	$(PYTHON) sim/fifo_test.py
	$(PYTHON) sim/divisor_test.py
	$(PYTHON) sim/equivalence.py
	$(PYTHON) sim/mapped_equivalence.py
	$(PYTHON) sim/performance.py
	$(PYTHON) sim/timing_limit.py
	$(PYTHON) sim/report.py
	$(PYTHON) sim/manifest.py
