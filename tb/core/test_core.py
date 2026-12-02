"""Integrated single-cycle core — see docs/interface_spec.md §11.

Runs a real program (software/programs/, loaded through elf2mem.sh's
$readmemh image) on the whole core and checks the results against values
computed here in Python, independently of the RTL:

  rv32i_selftest  every RV32I instruction; its signature area in memory is
                  compared word by word, and "OK\\n" must come out of the UART.
  hello           GCC-compiled C via startup.s + libgcc; every line it prints
                  over the UART pin is compared.

Both programs are also diffed against software/model/pyref.py (PRD NFR-04):
the register-write trace and UART bytes must match exactly. The run loop,
per-cycle X/opcode checks and pyref diff live in harness.py, shared with
tb/arch_test.
"""

import os

import cocotb

from harness import REPO, check_against_pyref, drain_uart, mem_word, run_program

PROGRAM = os.environ.get("PROGRAM", "rv32i_selftest")
PROGRAM_BIN = REPO / "software" / "programs" / "build" / f"{PROGRAM}.bin"
M = 0xFFFF_FFFF


def s32(x):
    x &= M
    return x - (1 << 32) if x & 0x8000_0000 else x


# ---------------------------------------------------------------------------
# rv32i_selftest
# ---------------------------------------------------------------------------

def selftest_signature():
    """Expected signature, entry by entry, in the order rv32i_selftest.S stores it."""
    a0, a1, a2, a3 = 0x12345678, 0xFFFFFF80, 5, 37
    sig = [
        (a0 + a1) & M, (a0 - a1) & M, (a0 << (a2 & 31)) & M,
        int(s32(a1) < s32(a0)), int(s32(a0) < s32(a1)),
        int(a1 < a0), int(a0 < a1),
        a0 ^ a1, a1 >> (a2 & 31), (s32(a1) >> (a2 & 31)) & M,
        a0 | a1, a0 & a1, (a0 << (a3 & 31)) & M,
        # I-type
        (a0 - 1) & M, int(s32(a1) < -127), int(a1 < M), int(a0 < 5),
        a0 ^ M, a0 | 0x0F0, a0 & 0x7F0, (a0 << 4) & M, a1 >> 4, (s32(a1) >> 4) & M,
        # U-type
        0xABCDE000, 0xFFC,
    ]
    word = 0xF1E2D3C4
    b = word.to_bytes(4, "little")

    def sext(v, bits):
        return (v - (1 << bits) if v >> (bits - 1) else v) & M

    sig += [
        word, sext(b[0], 8), b[0], sext(b[1], 8), b[3],
        sext(word & 0xFFFF, 16), word >> 16, sext(word >> 16, 16),
    ]
    word = (word & ~0x0000FF00 | (a0 & 0xFF) << 8) & M        # sb a0, 1
    sig.append(word)
    word = (word & 0x0000FFFF) | ((a1 & 0xFFFF) << 16)         # sh a1, 2
    sig.append(word)
    sig.append(a0)                                             # sw/lw via -4 offset

    branches = [
        (lambda x, y: x == y, a0, a0), (lambda x, y: x == y, a0, a1),
        (lambda x, y: x != y, a0, a1), (lambda x, y: x != y, a0, a0),
        (lambda x, y: s32(x) < s32(y), a1, a0), (lambda x, y: s32(x) < s32(y), a0, a1),
        (lambda x, y: s32(x) >= s32(y), a0, a1), (lambda x, y: s32(x) >= s32(y), a1, a0),
        (lambda x, y: s32(x) >= s32(y), a2, a2),
        (lambda x, y: x < y, a0, a1), (lambda x, y: x < y, a1, a0),
        (lambda x, y: x >= y, a1, a0), (lambda x, y: x >= y, a0, a1),
    ]
    sig += [int(f(x, y)) for f, x, y in branches]
    sig += [15, 8, 0, 8, 0, 42, 0, 3, 0x600D600D]
    return sig


@cocotb.test(skip=PROGRAM != "rv32i_selftest")
async def test_rv32i_selftest(dut):
    """Every RV32I instruction: signature in memory matches Python, UART prints OK."""
    run = await run_program(dut)
    expected = selftest_signature()
    got = [mem_word(dut, 0x8000 + 4 * i) for i in range(len(expected))]
    bad = [(i + 1, g, e) for i, (g, e) in enumerate(zip(got, expected)) if g != e]
    assert not bad, "signature mismatches (entry, got, expected): " + ", ".join(
        f"#{i}: {g:#010x} != {e:#010x}" for i, g, e in bad)
    assert mem_word(dut, 0x8000 + 4 * len(expected)) == 0, "signature longer than expected"

    await drain_uart(run, 3)
    assert run.uart == b"OK\n", f"UART: {bytes(run.uart)!r}"
    check_against_pyref(dut, run, PROGRAM_BIN)
    dut._log.info("selftest: %d signature entries OK, %d cycles", len(expected), run.cycles)


# ---------------------------------------------------------------------------
# hello (C)
# ---------------------------------------------------------------------------

def hello_expected():
    a = [[1, -2, 3, -4], [5, 6, -7, 8], [-9, 10, 11, -12], [13, -14, 15, 16]]
    b = [[2, 0, -1, 3], [-3, 4, 5, -6], [7, -8, 9, 10], [-11, 12, -13, 14]]
    c = [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]
    x, y = 0, 1
    for _ in range(30):
        x, y = y, x + y
    data = sorted([42, -7, 19, 0, -100, 64, 3, 3, 88, -1])
    lines = [
        "Hello from nanonpu",
        f"fib30={x}",
        f"mm_trace={sum(c[i][i] for i in range(4))}",
        f"mm_sum={sum(map(sum, c))}",
        "sorted=" + ",".join(map(str, data)),
        f"div={1000000007 // 97}",
        "DONE",
    ]
    return ("\n".join(lines) + "\n").encode()


@cocotb.test(skip=PROGRAM != "hello")
async def test_hello_c(dut):
    """GCC-compiled C (startup.s, .data/.bss, libgcc mul/div) prints the right results."""
    expected = hello_expected()
    run = await run_program(dut)
    await drain_uart(run, len(expected))
    assert bytes(run.uart) == expected, (
        f"UART output mismatch:\n got: {bytes(run.uart)!r}\n exp: {expected!r}")
    check_against_pyref(dut, run, PROGRAM_BIN)
    dut._log.info("hello: %d bytes over UART match, %d cycles", len(expected), run.cycles)
