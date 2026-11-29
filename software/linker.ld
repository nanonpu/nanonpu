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
    .text : { *(.text*) } > RAM
    .rodata : { *(.rodata*) *(.srodata*) } > RAM
    .data : { *(.data*) *(.sdata*) } > RAM

    /* .sbss is RISC-V's gp-relative small-data BSS (GCC puts small
     * uninitialized globals here instead of .bss) — it must be captured in
     * the same zeroed range as .bss, or startup.s's zero loop misses it. */
    _bss_start = .;
    .bss : { *(.bss*) *(.sbss*) *(COMMON) } > RAM
    _bss_end = .;

    /* Stack grows down from the top of RAM; startup.s points sp here. */
    _stack_top = ORIGIN(RAM) + LENGTH(RAM);
}
