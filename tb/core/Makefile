# Integrated single-cycle core. Runs one program per invocation:
#   SIM=icarus make                          # rv32i_selftest (default)
#   SIM=icarus make PROGRAM=hello
#   SIM=icarus make all-programs             # both
# The program is built by software/programs/Makefile and loaded through
# the real ELF -> $readmemh flow (core.MEM_INIT_FILE).

SIM ?= icarus
TOPLEVEL_LANG ?= verilog
PROGRAM ?= rv32i_selftest

RTL      := $(PWD)/../../rtl
PROG_DIR := $(PWD)/../../software/programs
HEX      := $(PROG_DIR)/build/$(PROGRAM).hex

VERILOG_SOURCES += $(RTL)/nanonpu_pkg.sv $(RTL)/alu.sv $(RTL)/regfile.sv \
                   $(RTL)/decoder.sv $(RTL)/control.sv $(RTL)/pc_fetch.sv \
                   $(RTL)/branch_unit.sv $(RTL)/data_mem.sv $(RTL)/uart_tx.sv \
                   $(RTL)/uart_rx.sv $(RTL)/mmio.sv $(RTL)/mem_arbiter.sv $(RTL)/core.sv
TOPLEVEL = core
MODULE   = test_core
SIM_BUILD = sim_build_$(PROGRAM)

# UART at divisor 1 (16 clocks/bit) so programs that print don't spend
# minutes of sim time on serial output. Real 115200-baud timing is covered
# by tb/mmio; the core only needs the same logic at a faster rate.
UART_BAUD ?= 6250000

ifeq ($(SIM),icarus)
COMPILE_ARGS += -Pcore.MEM_INIT_FILE=\"$(HEX)\" -Pcore.BAUD_RATE=$(UART_BAUD)
else
COMPILE_ARGS += -GMEM_INIT_FILE=\"$(HEX)\" -GBAUD_RATE=$(UART_BAUD)
endif

export PROGRAM UART_BAUD

include $(shell cocotb-config --makefiles)/Makefile.sim

# Build the program image before compiling the simulation.
$(SIM_BUILD)/sim.vvp $(SIM_BUILD)/Vtop: $(HEX)
$(HEX): FORCE
	$(MAKE) -C $(PROG_DIR) build/$(PROGRAM).hex

all-programs:
	$(MAKE) PROGRAM=rv32i_selftest
	$(MAKE) PROGRAM=hello

.PHONY: FORCE all-programs
