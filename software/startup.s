# Startup code — see docs/interface_spec.md §10.
# TODO(week 1): set up sp, zero .bss, call main, then loop forever.

    .section .text.start
    .global _start

_start:
    # TODO: la sp, _stack_top (once linker.ld defines it)
    # TODO: zero .bss from _bss_start to _bss_end
    call main
_hang:
    j _hang
