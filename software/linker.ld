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
    .rodata : { *(.rodata*) } > RAM
    .data : { *(.data*) } > RAM
    .bss : { *(.bss*) *(COMMON) } > RAM

    /* TODO: define _stack_top at the end of RAM once startup.s needs it. */
}
