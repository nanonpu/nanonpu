# CPU/NPU shared-memory arbitration, contended case (NAN-69, PRD FR-12).
#   SIM=icarus make
# The real core runs software/programs/bus_stress.S while the real NPU runs
# a matmul in the same memory (wrapper: arb_top.sv).

SIM ?= icarus
TOPLEVEL_LANG ?= verilog

RTL      := $(PWD)/../../rtl
PROG_DIR := $(PWD)/../../software/programs
HEX      := $(PROG_DIR)/build/bus_stress.hex

VERILOG_SOURCES += $(RTL)/nanonpu_pkg.sv $(RTL)/alu.sv $(RTL)/regfile.sv \
                   $(RTL)/decoder.sv $(RTL)/control.sv $(RTL)/pc_fetch.sv \
                   $(RTL)/branch_unit.sv $(RTL)/data_mem.sv $(RTL)/uart_tx.sv \
                   $(RTL)/uart_rx.sv $(RTL)/mmio.sv $(RTL)/mem_arbiter.sv $(RTL)/core.sv \
                   $(PWD)/../../npu/rtl/npu.sv $(PWD)/arb_top.sv
TOPLEVEL = arb_top
MODULE   = test_arbitration

ifeq ($(SIM),icarus)
COMPILE_ARGS += -Parb_top.MEM_INIT_FILE=\"$(HEX)\"
else
COMPILE_ARGS += -GMEM_INIT_FILE=\"$(HEX)\"
endif

export PYTHONPATH := $(PWD)/../core:$(PYTHONPATH)

include $(shell cocotb-config --makefiles)/Makefile.sim

$(SIM_BUILD)/sim.vvp $(SIM_BUILD)/Vtop: $(HEX)
$(HEX): FORCE
	$(MAKE) -C $(PROG_DIR) build/bus_stress.hex

.PHONY: FORCE
