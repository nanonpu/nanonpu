SIM ?= verilator
TOPLEVEL_LANG ?= verilog

VERILOG_SOURCES += $(PWD)/../../rtl/seg7.sv
TOPLEVEL = seg7
MODULE = test_seg7

# A short scan (4 clocks per digit) keeps the test fast.
ifeq ($(SIM),icarus)
COMPILE_ARGS += -Pseg7.SCAN_BITS=4
else
COMPILE_ARGS += -GSCAN_BITS=4
endif

include $(shell cocotb-config --makefiles)/Makefile.sim
