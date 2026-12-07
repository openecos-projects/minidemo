ROOT := ../..
.PHONY: test formal evaluate acceptance mmio

test:
	cd $(ROOT) && python3 ip/wdg/sim/legacy.py
	cd $(ROOT) && python3 ip/wdg/sim/run.py --opt 0
	cd $(ROOT) && python3 ip/wdg/sim/run.py
	cd $(ROOT) && python3 ip/wdg/sim/run.py --cw 8 --pw 4
	cd $(ROOT) && python3 ip/wdg/sim/run.py --cw 1 --pw 1
	cd $(ROOT) && python3 ip/wdg/sim/run.py --fault level
	cd $(ROOT) && python3 ip/wdg/sim/run.py --fault clear
	cd $(ROOT) && python3 ip/wdg/sim/run.py --fault feed
	cd $(ROOT) && python3 ip/wdg/sim/reset.py
	cd $(ROOT) && python3 ip/wdg/sim/reset.py --hold 1
	cd $(ROOT) && python3 ip/wdg/sim/reset.py --fault
formal:
	cd $(ROOT) && python3 ip/wdg/formal/prove.py
	cd $(ROOT) && python3 ip/wdg/formal/reset.py

evaluate:
	cd $(ROOT) && python3 ip/wdg/eval/close.py --variant legacy
	cd $(ROOT) && python3 ip/wdg/eval/close.py --variant reference
	cd $(ROOT) && python3 ip/wdg/eval/close.py --variant optimized

acceptance: test formal evaluate
	cd $(ROOT) && python3 ip/wdg/formal/prove.py --gate
	cd $(ROOT) && python3 ip/wdg/sim/run.py --gate
	cd $(ROOT) && python3 ip/wdg/sim/audit.py

mmio:
	cd $(ROOT) && python3 ip/wdg/sim/mmio.py
