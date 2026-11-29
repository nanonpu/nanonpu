"""Integrated single-cycle core — see docs/interface_spec.md §11.

Runs a real program (software/programs/, loaded through elf2mem.sh's
$readmemh image) on the whole core and checks the results against values
computed here in Python, independently of the RTL:

  rv32i_selftest  every RV32I instruction; its signature area in memory is
                  compared word by word, and "OK\\n" must come out of the UART.
  hello           GCC-compiled C via startup.s + libgcc; every line it prints
                  over the UART pin is compared.

Both programs are also diffed against software/model/pyref.py (PRD NFR-04):
the core's (pc, rd, value) register-write trace must equal pyref's entry for
entry, and the bytes sent to the UART must match pyref's TX log. pyref's
UART is infinitely fast (tx_busy always 0), so the core's extra spins in a
"wait while tx_busy" loop are the one thing left out of the diff: a poll
iteration whose UART STATUS load saw tx_busy = 1 is dropped, up to the
next time that load runs. Nothing else is filtered.

Every cycle a monitor also checks: pc and the writeback value are never X,
the fetched opcode is a real RV32I opcode, and pc stays word-aligned.
The run ends when pc parks on a jump-to-self (the program's final spin).
"""

import os
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

PROGRAM = os.environ.get("PROGRAM", "rv32i_selftest")
REPO = Path(__file__).resolve().parents[2]
PROGRAM_BIN = REPO / "software" / "programs" / "build" / f"{PROGRAM}.bin"

sys.path.insert(0, str(REPO / "software" / "model"))
import pyref  # noqa: E402

UART_STATUS = 0x1000_0004
OPCODE_LOAD = 0b0000011

CLK_NS = 10
UART_BAUD = int(os.environ.get("UART_BAUD", "115200"))      # set by the Makefile
BIT_NS = 16 * round(100_000_000 / 16 / UART_BAUD) * CLK_NS
MAX_CYCLES = 200_000      # both programs finish in < 30k cycles; a hang fails fast
M = 0xFFFF_FFFF

RV32I_OPCODES = {0b0110111, 0b0010111, 0b1101111, 0b1100111, 0b1100011,
                 0b0000011, 0b0100011, 0b0010011, 0b0110011, 0b0001111}


def s32(x):
    x &= M
    return x - (1 << 32) if x & 0x8000_0000 else x


def resolved(sig):
    return sig.value.is_resolvable


class Run:
    def __init__(self):
        self.cycles = 0
        self.uart = bytearray()
        self.parked_pc = None
        self.trace = []          # (pc, rd, value) for every committed register write
        self.poll_pc = None      # set while skipping a tx_busy=1 poll iteration


async def uart_listener(dut, run):
    """Decode every 8N1 byte the core sends on uart_tx."""
    while True:
        await FallingEdge(dut.uart_tx)
        await Timer(BIT_NS // 2, unit="ns")
        assert int(dut.uart_tx.value) == 0, "bad UART start bit"
        byte = 0
        for i in range(8):
            await Timer(BIT_NS, unit="ns")
            byte |= int(dut.uart_tx.value) << i
        await Timer(BIT_NS, unit="ns")
        assert int(dut.uart_tx.value) == 1, "bad UART stop bit"
        run.uart.append(byte)


async def run_program(dut):
    run = Run()
    cocotb.start_soon(Clock(dut.clk, CLK_NS, unit="ns").start())
    dut.uart_rx.value = 1
    dut.rst_n.value = 0
    for _ in range(3):
        await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1
    cocotb.start_soon(uart_listener(dut, run))

    # Reset was released on this falling edge, so the instruction at RESET_PC
    # is already on the bus: sample it before waiting for the next edge.
    await Timer(1, unit="ns")
    last_pc, same = None, 0
    while run.cycles < MAX_CYCLES:
        if run.cycles:
            await FallingEdge(dut.clk)             # combinational paths settled
        run.cycles += 1
        assert resolved(dut.pc), f"cycle {run.cycles}: pc is X"
        pc = int(dut.pc.value)
        assert pc % 4 == 0, f"cycle {run.cycles}: misaligned pc {pc:#x}"
        assert resolved(dut.instr), f"pc {pc:#x}: fetched X"
        opcode = int(dut.instr.value) & 0x7F
        assert opcode in RV32I_OPCODES, f"pc {pc:#x}: not an RV32I opcode ({opcode:07b})"
        if int(dut.reg_write.value):
            assert resolved(dut.wb_data), f"pc {pc:#x}: writeback value is X"

        # Trace for the pyref diff, minus UART tx_busy spin iterations.
        if run.poll_pc is not None and pc == run.poll_pc:
            run.poll_pc = None
        polls_busy = (opcode == OPCODE_LOAD and int(dut.alu_result.value) == UART_STATUS
                      and int(dut.load_data.value) & 1)
        if polls_busy:
            run.poll_pc = pc
        rd = int(dut.rd.value)
        if run.poll_pc is None and int(dut.reg_write.value) and rd != 0:
            run.trace.append((pc, rd, int(dut.wb_data.value)))

        same = same + 1 if pc == last_pc else 0
        last_pc = pc
        if same >= 3:                              # jump-to-self: program finished
            run.parked_pc = pc
            break
    assert run.parked_pc is not None, f"program did not finish in {MAX_CYCLES} cycles"
    return run


async def drain_uart(run, expected_len):
    for _ in range(expected_len * 12):
        if len(run.uart) >= expected_len:
            return
        await Timer(BIT_NS, unit="ns")


def mem_word(dut, byte_addr):
    return int(dut.u_mem.mem[byte_addr // 4].value)


def check_against_pyref(dut, run):
    """NFR-04: the core's register-write trace and UART bytes equal pyref's."""
    state = pyref.CpuState()
    image = PROGRAM_BIN.read_bytes()
    state.memory[: len(image)] = image
    ref = []
    for _ in range(MAX_CYCLES):
        pc_before = state.pc
        entry = pyref.step(state)
        if entry is not None:
            ref.append(entry)
        if state.pc == pc_before:
            break
    assert state.pc == run.parked_pc, f"pyref parked at {state.pc:#x}, core at {run.parked_pc:#x}"

    for i, (got, exp) in enumerate(zip(run.trace, ref)):
        assert got == exp, (f"trace diverges at write #{i}: core (pc={got[0]:#x}, x{got[1]}="
                            f"{got[2]:#010x}), pyref (pc={exp[0]:#x}, x{exp[1]}={exp[2]:#010x})")
    assert len(run.trace) == len(ref), f"core made {len(run.trace)} writes, pyref {len(ref)}"
    assert bytes(run.uart) == bytes(state.uart_tx_log), (
        f"UART: core {bytes(run.uart)!r}, pyref {bytes(state.uart_tx_log)!r}")
    dut._log.info("pyref: %d register writes and %d UART bytes match exactly",
                  len(ref), len(state.uart_tx_log))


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
    check_against_pyref(dut, run)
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
    check_against_pyref(dut, run)
    dut._log.info("hello: %d bytes over UART match, %d cycles", len(expected), run.cycles)
