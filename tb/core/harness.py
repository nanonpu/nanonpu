"""Shared harness for running a program on the integrated core (rtl/core.sv).

Used by tb/core (hand-written programs) and tb/arch_test (the official
RISC-V architectural tests). The program itself is loaded at elaboration
time through core.MEM_INIT_FILE (software/elf2mem.sh's $readmemh image).

run_program() resets the core and steps it one clock at a time until pc
parks on a jump-to-self. Every cycle it checks: pc and the writeback value
are never X, the fetched opcode is a real RV32I opcode, and pc stays
word-aligned. It also records the (pc, rd, value) register-write trace.

check_against_pyref() replays the same image in software/model/pyref.py and
requires an exact trace + UART match (PRD NFR-04). pyref's UART is
infinitely fast (tx_busy always 0), so the core's extra spins in a "wait
while tx_busy" loop are the one thing left out: a poll iteration whose UART
STATUS load saw tx_busy = 1 is dropped, up to the next time that load runs.
Nothing else is filtered.
"""

import os
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "software" / "model"))
import pyref  # noqa: E402

UART_STATUS = 0x1000_0004
OPCODE_LOAD = 0b0000011

CLK_NS = 10
UART_BAUD = int(os.environ.get("UART_BAUD", "115200"))      # set by the Makefile
BIT_NS = round(100_000_000 / UART_BAUD) * CLK_NS            # interface_spec §8 bit period
MAX_CYCLES = 200_000      # every program here finishes in < 30k cycles; a hang fails fast

RV32I_OPCODES = {0b0110111, 0b0010111, 0b1101111, 0b1100111, 0b1100011,
                 0b0000011, 0b0100011, 0b0010011, 0b0110011, 0b0001111}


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


async def run_program(dut, max_cycles=MAX_CYCLES, core=None):
    """Reset and run until pc parks. `dut` provides clk/rst_n/uart pins;
    `core` is the rtl/core.sv instance (default: dut itself). When the core is
    the top level, its NPU memory port is tied idle (no NPU attached)."""
    core = dut if core is None else core
    run = Run()
    cocotb.start_soon(Clock(dut.clk, CLK_NS, unit="ns").start())
    if core is dut:
        dut.npu_mem_valid.value = 0
        dut.npu_mem_write.value = 0
        dut.npu_mem_addr.value = 0
        dut.npu_mem_wdata.value = 0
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
    while run.cycles < max_cycles:
        if run.cycles:
            # Sample in the second half of the cycle: the BRAM data port
            # reads on the falling edge, so a load's value (and wb_data)
            # only settles just after it.
            await FallingEdge(dut.clk)
            await Timer(1, unit="ns")
        run.cycles += 1
        assert resolved(core.pc), f"cycle {run.cycles}: pc is X"
        pc = int(core.pc.value)
        assert pc % 4 == 0, f"cycle {run.cycles}: misaligned pc {pc:#x}"
        assert resolved(core.instr), f"pc {pc:#x}: fetched X"
        opcode = int(core.instr.value) & 0x7F
        assert opcode in RV32I_OPCODES, f"pc {pc:#x}: not an RV32I opcode ({opcode:07b})"
        if int(core.reg_write.value):
            assert resolved(core.wb_data), f"pc {pc:#x}: writeback value is X"

        # Trace for the pyref diff, minus UART tx_busy spin iterations.
        if run.poll_pc is not None and pc == run.poll_pc:
            run.poll_pc = None
        polls_busy = (opcode == OPCODE_LOAD and int(core.alu_result.value) == UART_STATUS
                      and int(core.load_data.value) & 1)
        if polls_busy:
            run.poll_pc = pc
        rd = int(core.rd.value)
        if run.poll_pc is None and int(core.reg_write.value) and rd != 0:
            run.trace.append((pc, rd, int(core.wb_data.value)))

        same = same + 1 if pc == last_pc else 0
        last_pc = pc
        if same >= 3:                              # jump-to-self: program finished
            run.parked_pc = pc
            break
    assert run.parked_pc is not None, f"program did not finish in {max_cycles} cycles"
    return run


async def drain_uart(run, expected_len):
    for _ in range(expected_len * 12):
        if len(run.uart) >= expected_len:
            return
        await Timer(BIT_NS, unit="ns")


def mem_word(dut, byte_addr):
    return int(dut.u_mem.mem[byte_addr // 4].value)


def run_pyref(bin_path, max_steps=MAX_CYCLES):
    """Run a flat image in pyref until it parks; return (state, trace).

    Main memory is sized to match the RTL's (core.MEM_DEPTH_WORDS, exported as
    MEM_WORDS by tb/arch_test). pyref reads its MAIN_MEM_SIZE module global at
    access time, so it's raised for the run and put back afterwards.
    """
    mem_bytes = 4 * int(os.environ.get("MEM_WORDS", pyref.MAIN_MEM_SIZE // 4))
    saved = pyref.MAIN_MEM_SIZE
    pyref.MAIN_MEM_SIZE = mem_bytes
    try:
        state = pyref.CpuState(memory=bytearray(mem_bytes))
        image = Path(bin_path).read_bytes()
        state.memory[: len(image)] = image
        trace = []
        for _ in range(max_steps):
            pc_before = state.pc
            entry = pyref.step(state)
            if entry is not None:
                trace.append(entry)
            if state.pc == pc_before:
                break
    finally:
        pyref.MAIN_MEM_SIZE = saved
    return state, trace


def check_against_pyref(dut, run, bin_path):
    """NFR-04: the core's register-write trace and UART bytes equal pyref's."""
    state, ref = run_pyref(bin_path)
    assert state.pc == run.parked_pc, f"pyref parked at {state.pc:#x}, core at {run.parked_pc:#x}"

    for i, (got, exp) in enumerate(zip(run.trace, ref)):
        assert got == exp, (f"trace diverges at write #{i}: core (pc={got[0]:#x}, x{got[1]}="
                            f"{got[2]:#010x}), pyref (pc={exp[0]:#x}, x{exp[1]}={exp[2]:#010x})")
    assert len(run.trace) == len(ref), f"core made {len(run.trace)} writes, pyref {len(ref)}"
    assert bytes(run.uart) == bytes(state.uart_tx_log), (
        f"UART: core {bytes(run.uart)!r}, pyref {bytes(state.uart_tx_log)!r}")
    dut._log.info("pyref: %d register writes and %d UART bytes match exactly",
                  len(ref), len(state.uart_tx_log))
    return state
