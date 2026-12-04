ROOT := ../..
.PHONY: test formal evaluate acceptance mmio

test:
	cd $(ROOT) && python3 ip/pwm/sim/legacy.py
	cd $(ROOT) && python3 ip/pwm/sim/run.py --opt 0
	cd $(ROOT) && python3 ip/pwm/sim/run.py
	cd $(ROOT) && python3 ip/pwm/sim/run.py --width 8
	cd $(ROOT) && python3 ip/pwm/sim/run.py --width 1
	cd $(ROOT) && python3 ip/pwm/sim/run.py --fault irq
	cd $(ROOT) && python3 ip/pwm/sim/run.py --fault clear
	cd $(ROOT) && python3 ip/pwm/sim/run.py --fault duty
formal:
	cd $(ROOT) && python3 ip/pwm/formal/prove.py
evaluate:
	cd $(ROOT) && python3 ip/pwm/eval/close.py --variant legacy
	cd $(ROOT) && python3 ip/pwm/eval/close.py --variant reference
	cd $(ROOT) && python3 ip/pwm/eval/close.py --variant optimized
acceptance: test formal evaluate
	cd $(ROOT) && python3 ip/pwm/formal/prove.py --gate
	cd $(ROOT) && python3 ip/pwm/sim/run.py --gate
	cd $(ROOT) && python3 ip/pwm/sim/audit.py
mmio:
	cd $(ROOT) && python3 ip/pwm/sim/mmio.py
