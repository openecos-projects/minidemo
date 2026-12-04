ROOT := ../..
.PHONY: test formal evaluate acceptance
test:
	cd $(ROOT) && python3 ip/plic/sim/legacy.py
	cd $(ROOT) && python3 ip/plic/sim/run.py --opt 0
	cd $(ROOT) && python3 ip/plic/sim/run.py
	cd $(ROOT) && python3 ip/plic/sim/run.py --opt 2
	cd $(ROOT) && python3 ip/plic/sim/run.py --fault tie
	cd $(ROOT) && python3 ip/plic/sim/run.py --fault decay
formal:
	cd $(ROOT) && python3 ip/plic/formal/prove.py
evaluate:
	cd $(ROOT) && python3 ip/plic/eval/close.py --variant legacy
	cd $(ROOT) && python3 ip/plic/eval/close.py --variant reference
	cd $(ROOT) && python3 ip/plic/eval/close.py --variant optimized
	cd $(ROOT) && python3 ip/plic/eval/evaluate.py --opt 2 --tag encoded --repair
acceptance: test formal evaluate
	cd $(ROOT) && python3 ip/plic/formal/prove.py --gate
	cd $(ROOT) && python3 ip/plic/sim/run.py --gate
	cd $(ROOT) && python3 ip/plic/sim/audit.py

.PHONY: mmio
mmio:
	cd $(ROOT) && python3 ip/plic/sim/mmio.py
