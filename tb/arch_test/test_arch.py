"""Official RISC-V RV32I architectural tests on the integrated core (NAN-58).

One test per invocation (ARCH_TEST=<name>, e.g. add-01), built from
riscv-arch-test 2.7.4 with tb/arch_test/model_test.h and loaded through the
real elf2mem.sh -> $readmemh flow. Two independent checks:

  1. The signature (memory from begin_signature to end_signature) equals
     the suite's official reference_output, word for word.
  2. The core's (pc, rd, value) register-write trace equals pyref.py's,
     entry for entry (PRD NFR-04), so a failure points at the exact
     instruction where the core and the model first disagree.

harness.run_program() also fails on any X in pc, the fetched instruction or
a writeback (NFR-01), and on any non-RV32I opcode.
"""

import os
from pathlib import Path

import cocotb

from harness import check_against_pyref, mem_word, run_program

HERE = Path(__file__).resolve().parent
ARCH_TEST = os.environ.get("ARCH_TEST", "add-01")
BUILD = HERE / "build"
REFERENCES = HERE / "riscv-arch-test" / "riscv-test-suite" / "rv32i_m" / "I" / "references"


def symbols(name):
    """begin_signature / end_signature addresses from `nm` output (build/<test>.sym)."""
    syms = {}
    for line in (BUILD / f"{name}.sym").read_text().splitlines():
        parts = line.split()
        if len(parts) == 3:
            syms[parts[2]] = int(parts[0], 16)
    return syms["begin_signature"], syms["end_signature"]


@cocotb.test()
async def test_arch(dut):
    """Signature matches the official reference; register trace matches pyref."""
    begin, end = symbols(ARCH_TEST)
    expected = [int(w, 16) for w in (REFERENCES / f"{ARCH_TEST}.reference_output").read_text().split()]

    run = await run_program(dut)

    got = [mem_word(dut, a) for a in range(begin, end, 4)]
    assert len(got) == len(expected), (
        f"{ARCH_TEST}: signature is {len(got)} words, reference has {len(expected)}")
    bad = [(i, g, e) for i, (g, e) in enumerate(zip(got, expected)) if g != e]
    assert not bad, f"{ARCH_TEST}: {len(bad)} signature words differ, first: " + ", ".join(
        f"word {i} @ {begin + 4 * i:#x}: {g:#010x} != {e:#010x}" for i, g, e in bad[:8])

    check_against_pyref(dut, run, BUILD / f"{ARCH_TEST}.bin")
    dut._log.info("%s: %d signature words match the official reference, %d cycles",
                  ARCH_TEST, len(expected), run.cycles)
