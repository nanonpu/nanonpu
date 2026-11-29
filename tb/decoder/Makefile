SIM ?= verilator
TOPLEVEL_LANG ?= verilog

VERILOG_SOURCES += $(PWD)/../../rtl/nanonpu_pkg.sv $(PWD)/../../rtl/decoder.sv
TOPLEVEL = decoder
MODULE = test_decoder

include $(shell cocotb-config --makefiles)/Makefile.sim
