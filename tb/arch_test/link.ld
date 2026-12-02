/* Linker script for the architectural tests: RAM at 0 like
 * software/linker.ld (interface_spec.md §8), with the suite's entry
 * section (.text.init) first so execution starts at RESET_PC = 0.
 * Sections are word-aligned for the word-wide elf2mem.sh .hex image.
 *
 * RAM is 4 MiB here, not the board's 64 KiB: the branch and jump tests pad
 * their code to exercise far offsets (jal reaches +-1 MiB), so they don't
 * fit in 64 KiB. tb/arch_test builds the core with a matching
 * MEM_DEPTH_WORDS; the ISA behaviour under test doesn't depend on it. */

OUTPUT_ARCH("riscv")
ENTRY(rvtest_entry_point)

MEMORY
{
    RAM (rwx) : ORIGIN = 0x00000000, LENGTH = 4M
}

SECTIONS
{
    .text : { *(.text.init) *(.text*) . = ALIGN(4); } > RAM
    .data : { *(.data*) *(.sdata*) *(.rodata*) . = ALIGN(4); } > RAM
    .bss  : { *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(4); } > RAM
}
