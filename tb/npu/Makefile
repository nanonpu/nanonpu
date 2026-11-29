SIM ?= verilator
TOPLEVEL_LANG = verilog
VERILOG_SOURCES = $(abspath ../../npu/rtl/npu.sv)
TOPLEVEL = npu
MODULE = test_npu
NPU_DRIVER_IMAGE ?= $(abspath ../../software/programs/build/npu_driver.bin)
export NPU_DRIVER_IMAGE

include $(shell cocotb-config --makefiles)/Makefile.sim

driver:
	$(MAKE) -C ../../software/programs build/npu_driver.hex
	$(MAKE) MODULE=test_npu_driver SIM_BUILD=sim_build/driver

.PHONY: driver
