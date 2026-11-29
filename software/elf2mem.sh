#!/usr/bin/env bash
# ELF -> memory-image flow — see docs/interface_spec.md §10, docs/prd.md §8.2 FR-05.
#
# Usage: software/elf2mem.sh <input.elf> <output-prefix>
#
# Produces two files from the same ELF, both starting at MAIN_MEM_BASE
# (0x0000_0000, interface_spec.md §8):
#   <output-prefix>.bin  - flat raw binary, byte 0 = address 0. This is the
#                          layout software/model/pyref.py's run() expects
#                          (a `bytes` object loaded straight into its
#                          memory array at pc=0).
#   <output-prefix>.hex  - Verilog hex (`-O verilog`), one 32-bit word per
#                          line ($readmemh-compatible), matching
#                          rtl/data_mem.sv's `logic [31:0] mem [...]` array,
#                          for once NAN-57/NAN-60 wire up an initial-contents
#                          load.
#
# Toolchain: this project's setup guide (docs/jira.md §2.2) calls for a
# prebuilt riscv32-unknown-elf GCC toolchain. Where that exact triple isn't
# installed, riscv64-elf-gcc/objcopy (Homebrew: riscv64-elf-gcc,
# riscv64-elf-binutils) is multilib and produces identical RV32I output
# with -march=rv32i -mabi=ilp32; this script accepts either prefix.

set -euo pipefail

if [[ $# -ne 2 ]]; then
    echo "usage: $0 <input.elf> <output-prefix>" >&2
    exit 1
fi

elf="$1"
out_prefix="$2"

objcopy=""
for candidate in riscv32-unknown-elf-objcopy riscv64-unknown-elf-objcopy riscv64-elf-objcopy; do
    if command -v "$candidate" >/dev/null 2>&1; then
        objcopy="$candidate"
        break
    fi
done
if [[ -z "$objcopy" ]]; then
    echo "error: no riscv32-unknown-elf-, riscv64-unknown-elf- or riscv64-elf-objcopy found on PATH" >&2
    exit 1
fi

"$objcopy" -O binary "$elf" "${out_prefix}.bin"
# --verilog-data-width 4: one 32-bit word per line, matching data_mem.sv's
# `logic [31:0] mem [DEPTH_WORDS]` array (the default is 1 byte/line, which
# needs reshaping before a plain $readmemh into a word-wide array works).
"$objcopy" -O verilog --verilog-data-width 4 "$elf" "${out_prefix}.hex"

echo "wrote ${out_prefix}.bin (flat binary, pyref.py format)"
echo "wrote ${out_prefix}.hex (Verilog hex, \$readmemh format)"
