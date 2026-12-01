# Included by the root Makefile; all paths are relative to minidemo/.
.PHONY: asic-test asic-console asic-build
asic-test:
	python3 sim/asic/run.py

asic-build: $(BUILD)/console.bin
	python3 sim/asic/run.py --build-only --uart-div $(UART_DIV)

asic-console: asic-build
	build/asic/console_obj/Vminidemo --flash build/console.bin --half-period-ps $(CONSOLE_HALF_PS) $(SIM_ARGS)
