"""7-segment driver testbench (NAN-80) -- see docs/interface_spec.md §9.

Built with SCAN_BITS=4, so each digit is lit for 4 clocks and a full scan
is 16. The expected segment patterns are written out independently of the
RTL's table, as the segments a person sees lit for each hex digit.
"""

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

CLKS_PER_DIGIT = 4

# Lit segments per hex digit, by segment letter.
SEGMENTS = {
    0x0: "abcdef", 0x1: "bc", 0x2: "abdeg", 0x3: "abcdg", 0x4: "bcfg",
    0x5: "acdfg", 0x6: "acdefg", 0x7: "abc", 0x8: "abcdefg", 0x9: "abcdfg",
    0xA: "abcefg", 0xB: "cdefg", 0xC: "adef", 0xD: "bcdeg", 0xE: "adefg",
    0xF: "aefg",
}


def seg_bits(digit):
    """Active-low seg[6:0] = {g,f,e,d,c,b,a}."""
    lit = sum(1 << "abcdefg".index(s) for s in SEGMENTS[digit])
    return ~lit & 0x7F


async def start(dut, value):
    """Wait 1 ns before any write: cocotb 2 + Icarus drop writes made at
    simulation time 0 (docs/cpu.md)."""
    await Timer(1, unit="ns")
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.value.value = value
    dut.rst_n.value = 0
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1


async def scan(dut):
    """Sample once per clock for one full scan; return {digit: set of (an, seg)}."""
    seen = {}
    for _ in range(4 * CLKS_PER_DIGIT):
        await FallingEdge(dut.clk)
        an = int(dut.an.value)
        assert int(dut.dp.value) == 1, "decimal point should stay off"
        assert bin(~an & 0xF).count("1") <= 1, f"more than one digit lit: an={an:04b}"
        if an != 0xF:
            digit = (~an & 0xF).bit_length() - 1
            seen.setdefault(digit, set()).add(int(dut.seg.value))
    return seen


@cocotb.test()
async def test_every_hex_digit_on_every_position(dut):
    """Each of the 16 hex values shows the right segments in each position."""
    await start(dut, 0)
    for d in range(16):
        dut.value.value = 0xF0000 | (d * 0x1111)
        seen = await scan(dut)
        assert set(seen) == {0, 1, 2, 3}, f"digits lit: {sorted(seen)}"
        for pos in range(4):
            assert seen[pos] == {seg_bits(d)}, f"hex {d:X} at digit {pos}: {seen[pos]}"


@cocotb.test()
async def test_digits_map_to_positions(dut):
    """Digit i shows nibble i; digit 0 is the rightmost (an[0])."""
    await start(dut, 0xF1234)
    seen = await scan(dut)
    assert seen == {0: {seg_bits(4)}, 1: {seg_bits(3)}, 2: {seg_bits(2)}, 3: {seg_bits(1)}}


@cocotb.test()
async def test_enables_blank_digits(dut):
    """A digit whose enable bit is 0 is never lit; all-zero enables = dark."""
    await start(dut, 0)
    rng = random.Random(80)
    for enables in range(16):
        dut.value.value = (enables << 16) | rng.getrandbits(16)
        seen = await scan(dut)
        assert set(seen) == {i for i in range(4) if enables >> i & 1}
