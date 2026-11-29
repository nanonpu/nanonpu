"""Data memory testbench — see docs/interface_spec.md §7."""

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, Timer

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
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.instr_addr.value = 0
    dut.addr.value = 0
    dut.write_data.value = 0
    dut.mem_read.value = 0
    dut.mem_write.value = 0
    dut.funct3.value = F3_WORD
    await RisingEdge(dut.clk)


async def store(dut, addr, data, funct3):
    dut.addr.value = addr
    dut.write_data.value = data & MASK32
    dut.funct3.value = funct3
    dut.mem_write.value = 1
    await RisingEdge(dut.clk)
    dut.mem_write.value = 0


async def load(dut, addr, funct3):
    dut.addr.value = addr
    dut.funct3.value = funct3
    dut.mem_read.value = 1
    await Timer(1, units="ns")
    val = dut.read_data.value.integer
    dut.mem_read.value = 0
    return val


@cocotb.test()
async def test_word_store_load_roundtrip(dut):
    await start(dut)
    await store(dut, 0x100, 0xDEADBEEF, F3_WORD)
    got = await load(dut, 0x100, F3_WORD)
    assert got == 0xDEADBEEF, f"got {got:#x}"


@cocotb.test()
async def test_instruction_fetch_is_combinational_and_full_word(dut):
    """instr_data reflects instr_addr with no clock edge needed, full word, no byte enables."""
    await start(dut)
    await store(dut, 0x200, 0x12345678, F3_WORD)

    dut.instr_addr.value = 0x200
    await Timer(1, units="ns")
    assert dut.instr_data.value.integer == 0x12345678


@cocotb.test()
async def test_byte_store_load_sign_and_zero_extend(dut):
    await start(dut)
    # Store a byte with the sign bit set (0x80 = -128 signed).
    await store(dut, 0x300, 0xFFFFFF80, F3_BYTE)

    signed_val = await load(dut, 0x300, F3_BYTE)
    assert signed_val == sext(0x80, 8), f"lb: got {signed_val:#x}"

    unsigned_val = await load(dut, 0x300, F3_BYTE_U)
    assert unsigned_val == 0x80, f"lbu: got {unsigned_val:#x}"


@cocotb.test()
async def test_half_store_load_sign_and_zero_extend(dut):
    await start(dut)
    await store(dut, 0x400, 0xFFFF8000, F3_HALF)  # 0x8000 = -32768 signed

    signed_val = await load(dut, 0x400, F3_HALF)
    assert signed_val == sext(0x8000, 16), f"lh: got {signed_val:#x}"

    unsigned_val = await load(dut, 0x400, F3_HALF_U)
    assert unsigned_val == 0x8000, f"lhu: got {unsigned_val:#x}"


@cocotb.test()
async def test_byte_store_does_not_clobber_neighbors(dut):
    """A byte store must touch only its own byte lane within the word."""
    await start(dut)
    await store(dut, 0x500, 0xAABBCCDD, F3_WORD)

    # Overwrite only byte 1 (addr[1:0] == 01) of this word.
    await store(dut, 0x501, 0x000000EE, F3_BYTE)
    got = await load(dut, 0x500, F3_WORD)
    assert got == 0xAABBEEDD, f"got {got:#x}, expected 0xAABBEEDD"

    # Overwrite only byte 3 (addr[1:0] == 11).
    await store(dut, 0x503, 0x00000011, F3_BYTE)
    got = await load(dut, 0x500, F3_WORD)
    assert got == 0x11BBEEDD, f"got {got:#x}, expected 0x11BBEEDD"


@cocotb.test()
async def test_half_store_does_not_clobber_other_half(dut):
    await start(dut)
    await store(dut, 0x600, 0xAABBCCDD, F3_WORD)

    # Overwrite only the upper half (addr[1] == 1).
    await store(dut, 0x602, 0x00001234, F3_HALF)
    got = await load(dut, 0x600, F3_WORD)
    assert got == 0x1234CCDD, f"got {got:#x}, expected 0x1234CCDD"


@cocotb.test()
async def test_random_byte_writes_against_model(dut):
    """Randomized byte-store/byte-load sweep checked against a Python model."""
    await start(dut)
    rng = random.Random(0xDA7A)
    model = {}

    # Keep every address inside one word (0x700..0x703) to stress the
    # byte-enable logic within a single word from several angles.
    base = 0x700
    for _ in range(200):
        off = rng.randint(0, 3)
        val = rng.randint(0, 0xFF)
        await store(dut, base + off, val, F3_BYTE)
        model[off] = val

        off_check = rng.choice(list(model.keys()))
        got = await load(dut, base + off_check, F3_BYTE_U)
        assert got == model[off_check], (
            f"byte@{off_check}: got {got:#x}, expected {model[off_check]:#x}"
        )
