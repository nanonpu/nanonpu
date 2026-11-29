SIM ?= verilator
TOPLEVEL_LANG ?= verilog

VERILOG_SOURCES += $(PWD)/../../rtl/nanonpu_pkg.sv $(PWD)/../../rtl/pc_fetch.sv
TOPLEVEL = pc_fetch
MODULE = test_pc_fetch

include $(shell cocotb-config --makefiles)/Makefile.sim
