"""Register file testbench — see docs/interface_spec.md §2."""

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge, ReadOnly, Timer

MASK = (1 << 32) - 1


async def write(dut, addr, data):
    """Drive a write and let it commit on the next rising edge."""
    dut.rd_we.value = 1
    dut.rd_addr.value = addr
    dut.rd_data.value = data & MASK
    await RisingEdge(dut.clk)
    dut.rd_we.value = 0


async def read(dut, rs1, rs2):
    """Set read addresses and sample the (combinational) read ports."""
    dut.rs1_addr.value = rs1
    dut.rs2_addr.value = rs2
    await Timer(1, units="ns")
    return dut.rs1_data.value.integer, dut.rs2_data.value.integer


@cocotb.test()
async def test_x0_is_always_zero(dut):
    """x0 reads zero before any write, and a write to it is ignored."""
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.rd_we.value = 0
    dut.rd_addr.value = 0
    dut.rd_data.value = 0
    dut.rs1_addr.value = 0
    dut.rs2_addr.value = 0
    await RisingEdge(dut.clk)

    r1, r2 = await read(dut, 0, 0)
    assert r1 == 0 and r2 == 0, "x0 must read zero before any write"

    await write(dut, 0, 0xDEADBEEF)
    r1, r2 = await read(dut, 0, 0)
    assert r1 == 0 and r2 == 0, "a write to x0 must be ignored"


@cocotb.test()
async def test_sweep_x1_to_x31(dut):
    """Write a distinct value to every register x1-x31 and read it back."""
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.rd_we.value = 0
    await RisingEdge(dut.clk)

    values = {i: (0x1000_0000 * (i % 8) + i) & MASK for i in range(1, 32)}
    for addr, data in values.items():
        await write(dut, addr, data)

    dut.rd_we.value = 0
    for addr, data in values.items():
        r1, r2 = await read(dut, addr, addr)
        assert r1 == data, f"x{addr}: rs1_data={r1:#x}, expected {data:#x}"
        assert r2 == data, f"x{addr}: rs2_data={r2:#x}, expected {data:#x}"


@cocotb.test()
async def test_no_same_cycle_write_then_read_forwarding(dut):
    """A write committing this edge must not be visible on the read ports
    until the *next* cycle — interface_spec.md §2's no-forwarding rule."""
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    addr = 5

    # Seed x5 with a known old value first.
    dut.rd_we.value = 0
    await RisingEdge(dut.clk)
    await write(dut, addr, 0x1111_1111)

    # Now issue a write to x5 and, on that very same cycle, point the read
    # ports at x5 too. The read must still return the OLD value, since the
    # write is synchronous and the read is a combinational view of the
    # array as it stood before this edge.
    dut.rs1_addr.value = addr
    dut.rs2_addr.value = addr
    dut.rd_we.value = 1
    dut.rd_addr.value = addr
    dut.rd_data.value = 0x2222_2222
    await ReadOnly()
    old_r1 = dut.rs1_data.value.integer
    old_r2 = dut.rs2_data.value.integer
    assert old_r1 == 0x1111_1111, (
        f"same-cycle read must see the pre-write value, got {old_r1:#x}"
    )
    assert old_r2 == 0x1111_1111

    await RisingEdge(dut.clk)
    dut.rd_we.value = 0
    r1, r2 = await read(dut, addr, addr)
    assert r1 == 0x2222_2222, f"next-cycle read must see the write, got {r1:#x}"
    assert r2 == 0x2222_2222


@cocotb.test()
async def test_random_writes_then_reads(dut):
    """Randomized sweep: a sequence of writes, each checked against a
    plain Python model of the register file, read back afterward."""
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.rd_we.value = 0
    await RisingEdge(dut.clk)

    rng = random.Random(0x5EED)
    model = [0] * 32

    for _ in range(200):
        addr = rng.randint(0, 31)
        data = rng.randint(0, MASK)
        await write(dut, addr, data)
        if addr != 0:
            model[addr] = data

    dut.rd_we.value = 0
    for addr in range(32):
        r1, r2 = await read(dut, addr, addr)
        assert r1 == model[addr], f"x{addr}: rs1_data={r1:#x}, expected {model[addr]:#x}"
        assert r2 == model[addr], f"x{addr}: rs2_data={r2:#x}, expected {model[addr]:#x}"
