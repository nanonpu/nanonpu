# Official RISC-V RV32I architectural tests on the integrated core (NAN-58).
#   bash fetch_suite.sh                       # once: riscv-arch-test 2.7.4, RV32I only
#   SIM=icarus make suite                     # all 38 tests, prints a summary
#   SIM=icarus make ARCH_TEST=add-01          # one test
# Each test is compiled from the suite with model_test.h + link.ld, turned
# into a $readmemh image by software/elf2mem.sh, and run on rtl/core.sv.

SIM ?= icarus
TOPLEVEL_LANG ?= verilog
ARCH_TEST ?= add-01

CROSS ?= riscv64-unknown-elf-
SUITE := $(PWD)/riscv-arch-test/riscv-test-suite
SRC   := $(SUITE)/rv32i_m/I/src
BUILD := $(PWD)/build
TESTS := $(sort $(basename $(notdir $(wildcard $(SRC)/*.S))))
RTL   := $(PWD)/../../rtl

VERILOG_SOURCES += $(RTL)/nanonpu_pkg.sv $(RTL)/alu.sv $(RTL)/regfile.sv \
                   $(RTL)/decoder.sv $(RTL)/control.sv $(RTL)/pc_fetch.sv \
                   $(RTL)/branch_unit.sv $(RTL)/data_mem.sv $(RTL)/uart_tx.sv \
                   $(RTL)/uart_rx.sv $(RTL)/mmio.sv $(RTL)/mem_arbiter.sv $(RTL)/core.sv
TOPLEVEL  = core
MODULE    = test_arch
SIM_BUILD = sim_build/$(ARCH_TEST)
COCOTB_RESULTS_FILE = results/$(ARCH_TEST).xml
HEX = $(BUILD)/$(ARCH_TEST).hex

# 4 MiB of simulated memory (must match link.ld): the branch/jump tests pad
# their code past the board's 64 KiB to exercise far offsets.
MEM_WORDS := 1048576

ifeq ($(SIM),icarus)
COMPILE_ARGS += -Pcore.MEM_INIT_FILE=\"$(HEX)\" -Pcore.MEM_DEPTH_WORDS=$(MEM_WORDS)
else
COMPILE_ARGS += -GMEM_INIT_FILE=\"$(HEX)\" -GMEM_DEPTH_WORDS=$(MEM_WORDS)
endif

export ARCH_TEST MEM_WORDS
export PYTHONPATH := $(PWD)/../core:$(PYTHONPATH)

include $(shell cocotb-config --makefiles)/Makefile.sim

$(SIM_BUILD)/sim.vvp $(SIM_BUILD)/Vtop: $(HEX)
$(COCOTB_RESULTS_FILE): | results

# Same flags the suite's reference flow uses: bare metal, no C runtime.
$(BUILD)/%.elf: $(SRC)/%.S model_test.h link.ld | $(BUILD)
	$(CROSS)gcc -march=rv32i -mabi=ilp32 -static -nostdlib -nostartfiles \
	    -Wl,--no-warn-rwx-segments -T link.ld -I $(SUITE)/env -I $(PWD) \
	    -DXLEN=32 $< -o $@

$(BUILD)/%.hex: $(BUILD)/%.elf ../../software/elf2mem.sh
	bash ../../software/elf2mem.sh $< $(BUILD)/$* > /dev/null
	$(CROSS)nm $< > $(BUILD)/$*.sym

$(BUILD) results:
	mkdir -p $@

# Run every test; list failures and exit non-zero if any.
suite:
	@test -d $(SRC) || { echo "suite missing: run 'bash fetch_suite.sh' first"; exit 1; }
	@pass=0; fail=""; \
	for t in $(TESTS); do \
	    if $(MAKE) --no-print-directory ARCH_TEST=$$t > results/$$t.log 2>&1 \
	       && grep -q 'FAIL=0' results/$$t.log; then \
	        pass=$$((pass+1)); echo "PASS $$t"; \
	    else \
	        fail="$$fail $$t"; echo "FAIL $$t  (see results/$$t.log)"; \
	    fi; \
	done; \
	echo "== $$pass/$(words $(TESTS)) RV32I architectural tests passed =="; \
	test -z "$$fail" || { echo "failed:$$fail"; exit 1; }
suite: | results

.PHONY: suite
.SECONDARY:    # keep build/*.elf (make would delete them as intermediates)
