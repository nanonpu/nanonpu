"""Data memory testbench — see docs/interface_spec.md §7.

Synchronous-read dual-port block RAM (NAN-85):
  - fetch port: instr_data is registered from instr_addr on the RISING edge
  - data port:  reads and writes happen on the FALLING edge; read_data is the
                registered word, sized/extended by funct3 and addr[1:0]
"""

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

MASK32 = (1 << 32) - 1

F3_BYTE = 0b000
F3_HALF = 0b001
F3_WORD = 0b010
F3_BYTE_U = 0b100
F3_HALF_U = 0b101


def sext(value, bits):
    value &= (1 << bits) - 1
    if value & (1 << (bits - 1)):
        value -= 1 << bits
    return value & MASK32


async def start(dut):
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.instr_addr.value = 0
    dut.addr.value = 0
    dut.write_data.value = 0
    dut.mem_read.value = 0
    dut.mem_write.value = 0
    dut.funct3.value = F3_WORD
    await RisingEdge(dut.clk)


async def store(dut, addr, data, funct3):
    """Drive a store; it commits on the next falling edge."""
    dut.addr.value = addr
    dut.write_data.value = data & MASK32
    dut.funct3.value = funct3
    dut.mem_write.value = 1
    await FallingEdge(dut.clk)
    await Timer(1, unit="ns")
    dut.mem_write.value = 0


async def load(dut, addr, funct3):
    """Drive a load; the word is latched on the next falling edge."""
    dut.addr.value = addr
    dut.funct3.value = funct3
    dut.mem_read.value = 1
    await FallingEdge(dut.clk)
    await Timer(1, unit="ns")
    val = int(dut.read_data.value)
    dut.mem_read.value = 0
    return val


async def fetch(dut, addr):
    """Drive instr_addr; the word is latched on the next rising edge."""
    dut.instr_addr.value = addr
    await RisingEdge(dut.clk)
    await Timer(1, unit="ns")
    return int(dut.instr_data.value)


@cocotb.test()
async def test_word_store_load_roundtrip(dut):
    await start(dut)
    await store(dut, 0x100, 0xDEADBEEF, F3_WORD)
    got = await load(dut, 0x100, F3_WORD)
    assert got == 0xDEADBEEF, f"got {got:#x}"


@cocotb.test()
async def test_fetch_is_registered_on_rising_edge(dut):
    """instr_data changes only on a rising edge, then holds all cycle."""
    await start(dut)
    await store(dut, 0x200, 0x12345678, F3_WORD)
    await store(dut, 0x204, 0x9ABCDEF0, F3_WORD)
    assert await fetch(dut, 0x200) == 0x12345678

    # Move the address mid-cycle: the output must not follow until the edge.
    await FallingEdge(dut.clk)
    dut.instr_addr.value = 0x204
    await Timer(2, unit="ns")
    assert int(dut.instr_data.value) == 0x12345678, "fetch port is not registered"
    await RisingEdge(dut.clk)
    await Timer(1, unit="ns")
    assert int(dut.instr_data.value) == 0x9ABCDEF0


@cocotb.test()
async def test_data_read_is_registered_on_falling_edge(dut):
    """read_data's word only changes on a falling edge, not when addr moves."""
    await start(dut)
    await store(dut, 0x210, 0x11111111, F3_WORD)
    await store(dut, 0x214, 0x22222222, F3_WORD)
    assert await load(dut, 0x210, F3_WORD) == 0x11111111

    await RisingEdge(dut.clk)
    dut.addr.value = 0x214
    await Timer(2, unit="ns")
    assert int(dut.read_data.value) == 0x11111111, "data port is not registered"
    await FallingEdge(dut.clk)
    await Timer(1, unit="ns")
    assert int(dut.read_data.value) == 0x22222222


@cocotb.test()
async def test_fetch_and_data_ports_are_independent(dut):
    """Both ports work in the same cycle on different addresses."""
    await start(dut)
    await store(dut, 0x220, 0xAAAA0001, F3_WORD)
    await store(dut, 0x224, 0xBBBB0002, F3_WORD)
    dut.instr_addr.value = 0x220
    dut.addr.value = 0x224
    dut.funct3.value = F3_WORD
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    await Timer(1, unit="ns")
    assert int(dut.instr_data.value) == 0xAAAA0001
    assert int(dut.read_data.value) == 0xBBBB0002


@cocotb.test()
async def test_store_then_fetch_sees_new_word(dut):
    """A store (falling edge) is visible to the fetch on the next rising edge."""
    await start(dut)
    await store(dut, 0x230, 0x0000_0013, F3_WORD)       # nop
    assert await fetch(dut, 0x230) == 0x0000_0013


@cocotb.test()
async def test_byte_store_load_sign_and_zero_extend(dut):
    await start(dut)
    await store(dut, 0x300, 0xFFFFFF80, F3_BYTE)         # 0x80 = -128 signed
    assert await load(dut, 0x300, F3_BYTE) == sext(0x80, 8)
    assert await load(dut, 0x300, F3_BYTE_U) == 0x80


@cocotb.test()
async def test_half_store_load_sign_and_zero_extend(dut):
    await start(dut)
    await store(dut, 0x400, 0xFFFF8000, F3_HALF)         # 0x8000 = -32768 signed
    assert await load(dut, 0x400, F3_HALF) == sext(0x8000, 16)
    assert await load(dut, 0x400, F3_HALF_U) == 0x8000


@cocotb.test()
async def test_byte_store_does_not_clobber_neighbors(dut):
    """A byte store must touch only its own byte lane within the word."""
    await start(dut)
    await store(dut, 0x500, 0xAABBCCDD, F3_WORD)
    await store(dut, 0x501, 0x000000EE, F3_BYTE)
    got = await load(dut, 0x500, F3_WORD)
    assert got == 0xAABBEEDD, f"got {got:#x}, expected 0xAABBEEDD"
    await store(dut, 0x503, 0x00000011, F3_BYTE)
    got = await load(dut, 0x500, F3_WORD)
    assert got == 0x11BBEEDD, f"got {got:#x}, expected 0x11BBEEDD"


@cocotb.test()
async def test_half_store_does_not_clobber_other_half(dut):
    await start(dut)
    await store(dut, 0x600, 0xAABBCCDD, F3_WORD)
    await store(dut, 0x602, 0x00001234, F3_HALF)
    got = await load(dut, 0x600, F3_WORD)
    assert got == 0x1234CCDD, f"got {got:#x}, expected 0x1234CCDD"


@cocotb.test()
async def test_random_byte_writes_against_model(dut):
    """Randomized byte-store/byte-load sweep checked against a Python model."""
    await start(dut)
    rng = random.Random(0xDA7A)
    model = {}
    base = 0x700
    for _ in range(200):
        off = rng.randint(0, 3)
        val = rng.randint(0, 0xFF)
        await store(dut, base + off, val, F3_BYTE)
        model[off] = val
        off_check = rng.choice(list(model.keys()))
        got = await load(dut, base + off_check, F3_BYTE_U)
        assert got == model[off_check], (
            f"byte@{off_check}: got {got:#x}, expected {model[off_check]:#x}")
