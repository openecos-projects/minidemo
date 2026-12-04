ROOT := ../..
.PHONY: test formal evaluate acceptance mmio

test:
	cd $(ROOT) && python3 ip/timer/sim/legacy.py
	cd $(ROOT) && python3 ip/timer/sim/run.py --opt 0
	cd $(ROOT) && python3 ip/timer/sim/run.py
	cd $(ROOT) && python3 ip/timer/sim/run.py --cw 8 --pw 4
	cd $(ROOT) && python3 ip/timer/sim/run.py --cw 1 --pw 1
	cd $(ROOT) && python3 ip/timer/sim/run.py --fault level
	cd $(ROOT) && python3 ip/timer/sim/run.py --fault clear
	cd $(ROOT) && python3 ip/timer/sim/run.py --fault capture
formal:
	cd $(ROOT) && python3 ip/timer/formal/prove.py

evaluate:
	cd $(ROOT) && python3 ip/timer/eval/close.py --variant legacy
	cd $(ROOT) && python3 ip/timer/eval/close.py --variant reference
	cd $(ROOT) && python3 ip/timer/eval/close.py --variant optimized

acceptance: test formal evaluate
	cd $(ROOT) && python3 ip/timer/formal/prove.py --gate
	cd $(ROOT) && python3 ip/timer/sim/run.py --gate
	cd $(ROOT) && python3 ip/timer/sim/audit.py

mmio:
	cd $(ROOT) && python3 ip/timer/sim/mmio.py
