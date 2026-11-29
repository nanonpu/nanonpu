SIM ?= verilator
TOPLEVEL_LANG ?= verilog

VERILOG_SOURCES += $(PWD)/../../rtl/nanonpu_pkg.sv $(PWD)/../../rtl/data_mem.sv
TOPLEVEL = data_mem
MODULE = test_data_mem

include $(shell cocotb-config --makefiles)/Makefile.sim
