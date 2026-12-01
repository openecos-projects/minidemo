.PHONY: all evaluate test report equivalence
all: evaluate test report

evaluate:
	python3 evaluate_oldip.py
	python3 timing_limit_oldip.py
	python3 evaluate.py baseline
	python3 evaluate.py uart_opt
	python3 evaluate.py general
	python3 timing_limit.py baseline
	python3 timing_limit.py uart_opt
	python3 timing_limit.py general

test:
	python3 simulate_oldip.py all_oldip
	python3 simulate_oldip.py all_oldip --gate
	python3 simulate.py baseline
	python3 simulate.py uart_opt
	python3 simulate.py general
	python3 simulate.py baseline --gate
	python3 simulate.py uart_opt --gate
	python3 simulate.py general --gate
	python3 benchmark_four.py

equivalence:
	python3 equivalence.py baseline
	python3 equivalence.py uart_opt
	python3 equivalence.py general

report:
	python3 report_four.py
