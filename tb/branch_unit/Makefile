SIM ?= verilator
TOPLEVEL_LANG ?= verilog

VERILOG_SOURCES += $(PWD)/../../rtl/nanonpu_pkg.sv $(PWD)/../../rtl/branch_unit.sv
TOPLEVEL = branch_unit
MODULE = test_branch_unit

include $(shell cocotb-config --makefiles)/Makefile.sim
