"""MMIO testbench — see docs/interface_spec.md §8. TODO(week 1): UART loopback + cycle counter."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge


@cocotb.test()
async def test_cycle_counter_increments_placeholder(dut):
    """Placeholder: cycle counter should increment by exactly N after N clock edges."""
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.rst_n.value = 0
    await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)
    before = dut.cycle_count.value.integer
    for _ in range(10):
        await RisingEdge(dut.clk)
    after = dut.cycle_count.value.integer
    assert after - before == 10
    # TODO: add UART loopback test once mmio address decode + uart wiring is implemented.
