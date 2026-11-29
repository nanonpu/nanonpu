"""Register file testbench — see docs/interface_spec.md §2. TODO(week 1): fill in."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge


@cocotb.test()
async def test_regfile_x0_is_zero_placeholder(dut):
    """Placeholder: x0 must always read zero, even after a write."""
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    await RisingEdge(dut.clk)
    # TODO: write x0, read it back, assert zero. Then sweep x1-x31.
