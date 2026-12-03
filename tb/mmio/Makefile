SIM ?= verilator
TOPLEVEL_LANG ?= verilog

VERILOG_SOURCES += $(PWD)/../../rtl/nanonpu_pkg.sv $(PWD)/../../rtl/mmio.sv $(PWD)/../../rtl/uart_tx.sv $(PWD)/../../rtl/uart_rx.sv
TOPLEVEL = mmio
MODULE = test_mmio

ifeq ($(SIM),icarus)
COMPILE_ARGS += -Pmmio.ENABLE_NPU=1
else
COMPILE_ARGS += -GENABLE_NPU=1
endif

include $(shell cocotb-config --makefiles)/Makefile.sim
