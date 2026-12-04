ROOT := ../..
.PHONY: test formal evaluate acceptance mmio pads
test:
	cd $(ROOT) && python3 ip/gpio/sim/legacy.py
	cd $(ROOT) && python3 ip/gpio/sim/run.py --opt 0
	cd $(ROOT) && python3 ip/gpio/sim/run.py --opt 1
	cd $(ROOT) && python3 ip/gpio/sim/run.py --opt 2
	cd $(ROOT) && python3 ip/gpio/sim/run.py --opt 3
	cd $(ROOT) && python3 ip/gpio/sim/run.py
	cd $(ROOT) && python3 ip/gpio/sim/run.py --width 1
	cd $(ROOT) && python3 ip/gpio/sim/run.py --width 8 --iof-reset 0
	cd $(ROOT) && python3 ip/gpio/sim/run.py --width 16
	cd $(ROOT) && python3 ip/gpio/sim/run.py --fault lost
	cd $(ROOT) && python3 ip/gpio/sim/run.py --fault clear
	cd $(ROOT) && python3 ip/gpio/sim/run.py --fault mux
formal:
	cd $(ROOT) && python3 ip/gpio/formal/prove.py
evaluate:
	cd $(ROOT) && python3 ip/gpio/eval/close.py --variant legacy
	cd $(ROOT) && python3 ip/gpio/eval/close.py --variant reference
	cd $(ROOT) && python3 ip/gpio/eval/close.py --variant optimized
acceptance: test formal evaluate
	cd $(ROOT) && python3 ip/gpio/formal/prove.py --gate
	cd $(ROOT) && python3 ip/gpio/sim/run.py --gate
	cd $(ROOT) && python3 ip/gpio/sim/audit.py
mmio:
	cd $(ROOT) && python3 ip/gpio/sim/mmio.py
pads:
	cd $(ROOT) && python3 ip/gpio/sim/pad.py
