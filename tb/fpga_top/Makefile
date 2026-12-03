# The whole Basys 3 design (fpga_top: clock divider, reset sync, core) running
# a GCC-compiled C program at the real 100 MHz board clock and 115200 baud.
#   SIM=icarus make                 # hello (default)
#   SIM=icarus make PROGRAM=<name>  # another software/programs image

SIM ?= icarus
TOPLEVEL_LANG = verilog
PROGRAM ?= hello

RTL      := $(PWD)/../../rtl
PROG_DIR := $(PWD)/../../software/programs
HEX      := $(PROG_DIR)/build/$(PROGRAM).hex

VERILOG_SOURCES = $(RTL)/nanonpu_pkg.sv $(RTL)/alu.sv $(RTL)/regfile.sv \
                  $(RTL)/decoder.sv $(RTL)/control.sv $(RTL)/pc_fetch.sv \
                  $(RTL)/branch_unit.sv $(RTL)/data_mem.sv $(RTL)/uart_tx.sv \
                  $(RTL)/uart_rx.sv $(RTL)/mmio.sv $(RTL)/mem_arbiter.sv $(RTL)/core.sv \
                  $(RTL)/../npu/rtl/npu.sv $(RTL)/seg7.sv $(RTL)/fpga_top.sv
TOPLEVEL = fpga_top
MODULE   = test_fpga_top
SIM_BUILD = sim_build/$(PROGRAM)

ifeq ($(SIM),icarus)
COMPILE_ARGS += -Pfpga_top.MEM_INIT_FILE=\"$(HEX)\"
else
COMPILE_ARGS += -GMEM_INIT_FILE=\"$(HEX)\"
endif

export PROGRAM
export PYTHONPATH := $(PWD)/../core:$(PROG_DIR):$(PYTHONPATH)

include $(shell cocotb-config --makefiles)/Makefile.sim

$(SIM_BUILD)/sim.vvp $(SIM_BUILD)/Vtop: $(HEX)
ifeq ($(filter $(PROGRAM),nan78 nan79_demo),)
$(HEX): FORCE
	$(MAKE) -C $(PROG_DIR) build/$(PROGRAM).hex
endif

.PHONY: FORCE
