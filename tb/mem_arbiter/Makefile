SIM ?= icarus
TOPLEVEL_LANG ?= verilog

VERILOG_SOURCES += $(PWD)/../../rtl/nanonpu_pkg.sv $(PWD)/../../rtl/mem_arbiter.sv
TOPLEVEL = mem_arbiter
MODULE = test_mem_arbiter

include $(shell cocotb-config --makefiles)/Makefile.sim
