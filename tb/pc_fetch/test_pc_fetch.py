"""PC/fetch testbench — see docs/interface_spec.md §5. TODO(week 1): fill in."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge


@cocotb.test()
async def test_pc_reset_placeholder(dut):
    """Placeholder: after reset, PC should equal RESET_PC (default 0)."""
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.rst_n.value = 0
    dut.branch_taken.value = 0
    dut.jump_taken.value = 0
    dut.branch_target.value = 0
    dut.jump_target.value = 0
    await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    await RisingEdge(dut.clk)
    assert dut.pc.value == 0
    # TODO: sequential increment, branch taken, jump taken cases.
