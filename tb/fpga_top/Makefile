SIM ?= verilator
TOPLEVEL_LANG = verilog
VERILOG_SOURCES = $(abspath ../../rtl/uart_rx.sv ../../rtl/uart_tx.sv ../../rtl/fpga_top.sv)
TOPLEVEL = fpga_top
MODULE = test_fpga_top

include $(shell cocotb-config --makefiles)/Makefile.sim
