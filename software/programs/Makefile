# Builds the hand-written test programs into memory images for the core.
#   make            -> build/<prog>.elf, .hex ($readmemh), .bin (flat), .dis
# Needs a RISC-V GCC (riscv32-unknown-elf- or riscv64-unknown-elf-; the
# latter is multilib and produces identical RV32I output with these flags).

CROSS   ?= riscv64-unknown-elf-
CC      := $(CROSS)gcc
OBJDUMP := $(CROSS)objdump
ARCH    := -march=rv32i -mabi=ilp32
CFLAGS  := $(ARCH) -O2 -ffreestanding -fno-builtin -Wall -Wextra
LDFLAGS := $(ARCH) -nostdlib -T ../linker.ld -Wl,--no-warn-rwx-segments

BUILD    := build
PROGRAMS := rv32i_selftest hello npu_driver bus_stress

all: $(foreach p,$(PROGRAMS),$(BUILD)/$(p).hex)

# Bare-metal assembly: its own _start, no startup.s.
$(BUILD)/rv32i_selftest.elf: rv32i_selftest.S ../linker.ld | $(BUILD)
	$(CC) $(ARCH) $(LDFLAGS) $< -o $@

$(BUILD)/npu_driver.elf: npu_driver.S ../linker.ld | $(BUILD)
	$(CC) $(ARCH) $(LDFLAGS) $< -o $@

$(BUILD)/bus_stress.elf: bus_stress.S ../linker.ld | $(BUILD)
	$(CC) $(ARCH) $(LDFLAGS) $< -o $@

# C: startup.s sets sp, zeroes .bss, calls main; libgcc supplies mul/div.
$(BUILD)/hello.elf: hello.c ../startup.s ../linker.ld | $(BUILD)
	$(CC) $(CFLAGS) $(LDFLAGS) ../startup.s hello.c -lgcc -o $@

$(BUILD)/%.hex: $(BUILD)/%.elf ../elf2mem.sh
	bash ../elf2mem.sh $< $(BUILD)/$*
	$(OBJDUMP) -d $< > $(BUILD)/$*.dis

$(BUILD):
	mkdir -p $@

clean:
	rm -rf $(BUILD)

.PHONY: all clean
.SECONDARY:
