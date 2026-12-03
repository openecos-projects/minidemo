ROOT := $(abspath $(dir $(lastword $(MAKEFILE_LIST)))/../..)
.DEFAULT_GOAL := test
.NOTPARALLEL:
.PHONY: test formal evaluate gate acceptance
test:
	cd $(ROOT) && python3 ip/i2c/sim/model_test.py
	cd $(ROOT) && python3 ip/i2c/sim/run.py
	cd $(ROOT) && python3 ip/i2c/sim/run.py --fault 1
	cd $(ROOT) && python3 ip/i2c/sim/run.py --fault 2
	cd $(ROOT) && python3 ip/i2c/sim/run.py --fault 3
	cd $(ROOT) && python3 ip/i2c/sim/vendor.py
	cd $(ROOT) && python3 ip/i2c/sim/pad.py
	cd $(ROOT) && python3 ip/i2c/sim/mmio.py
formal:
	cd $(ROOT) && python3 ip/i2c/formal/equivalence.py
evaluate:
	cd $(ROOT) && python3 ip/i2c/eval/close.py --variant original
	cd $(ROOT) && python3 ip/i2c/eval/close.py --variant optimized
	cd $(ROOT) && python3 ip/i2c/eval/frequency.py
gate:
	cd $(ROOT) && python3 ip/i2c/formal/mapped.py
	cd $(ROOT) && python3 ip/i2c/sim/run.py --gate
acceptance: test formal evaluate gate
	cd $(ROOT) && python3 ip/i2c/sim/audit.py
