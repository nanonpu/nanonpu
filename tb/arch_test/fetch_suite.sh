#!/usr/bin/env bash
# Fetch the official RISC-V architectural test suite (RV32I only) into
# tb/arch_test/riscv-arch-test/ (git-ignored). See docs/cpu.md, NAN-58.
#
# Pinned to release 2.7.4: the last line that ships official reference
# signatures (riscv-test-suite/rv32i_m/I/references/). Newer releases drop
# them and need the Sail model to regenerate them.
#
# Sparse, shallow clone: only the RV32I tests, their references and the
# shared test headers (~3 MB), not the whole repository.

set -euo pipefail

TAG=2.7.4
URL=https://github.com/riscv-non-isa/riscv-arch-test.git
DEST="$(cd "$(dirname "$0")" && pwd)/riscv-arch-test"
ARCH_TEST_H="$DEST/riscv-test-suite/env/arch_test.h"

if [[ ! -d "$DEST/riscv-test-suite/rv32i_m/I/references" ]]; then
    rm -rf "$DEST"
    git clone --quiet --depth 1 --branch "$TAG" --filter=blob:none --sparse "$URL" "$DEST"
    git -C "$DEST" sparse-checkout set riscv-test-suite/env riscv-test-suite/rv32i_m/I
    echo "fetched riscv-arch-test $TAG (RV32I) into $DEST"
fi

# Assembler-compatibility patch (idempotent). TEST_JALR_OP seeds rd with
# `LA(rd, 5b)`, the address of its own first instruction. binutils >= 2.40
# rejects `la x0, ...`, which jalr-01 uses. `auipc rd, 0; addi rd, rd, 0` at
# that label is the same value in the same two instructions, so code layout
# and signatures are unchanged (and still checked against the official
# reference_output).
sed -i 's/^    LA(rd,5b                                 ) ;\\$/    auipc rd, 0; addi rd, rd, 0               ;\\/' "$ARCH_TEST_H"
grep -q 'auipc rd, 0; addi rd, rd, 0' "$ARCH_TEST_H" || { echo "jalr patch did not apply" >&2; exit 1; }
