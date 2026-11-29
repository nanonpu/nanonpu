/* Linker script — memory layout, see docs/interface_spec.md §10.
 * RAM size/base matches MAIN_MEM_BASE/MAIN_MEM_SIZE in rtl/nanonpu_pkg.sv
 * and docs/interface_spec.md §8 (64 KiB at 0x0000_0000).
 */

MEMORY
{
    RAM (rwx) : ORIGIN = 0x00000000, LENGTH = 64K
}

SECTIONS
{
    /* Every section starts and ends word-aligned: elf2mem.sh emits one
     * 32-bit word per line (--verilog-data-width 4), which only lines up
     * with data_mem's word array when section boundaries are multiples of
     * 4, and startup.s zeroes .bss a word at a time. */
    .text : { *(.text.start) *(.text*) . = ALIGN(4); } > RAM
    .rodata : { *(.rodata*) *(.srodata*) . = ALIGN(4); } > RAM
    .data : { *(.data*) *(.sdata*) . = ALIGN(4); } > RAM

    /* .sbss is RISC-V's gp-relative small-data BSS (GCC puts small
     * uninitialized globals here instead of .bss) — it must be captured in
     * the same zeroed range as .bss, or startup.s's zero loop misses it. */
    . = ALIGN(4);
    _bss_start = .;
    .bss : { *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(4); } > RAM
    _bss_end = .;

    /* Stack grows down from the top of RAM; startup.s points sp here. */
    _stack_top = ORIGIN(RAM) + LENGTH(RAM);
}
