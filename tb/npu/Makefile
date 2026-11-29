SIM ?= verilator
TOPLEVEL_LANG = verilog
VERILOG_SOURCES = $(abspath ../../npu/rtl/npu.sv)
TOPLEVEL = npu
MODULE = test_npu

include $(shell cocotb-config --makefiles)/Makefile.sim
