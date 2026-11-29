"""Data memory testbench — see docs/interface_spec.md §7. TODO(week 1): fill in."""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge


@cocotb.test()
async def test_data_mem_word_store_load_placeholder(dut):
    """Placeholder: store a word then load it back at the same address."""
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.addr.value = 0
    dut.write_data.value = 0xDEADBEEF
    dut.funct3.value = 0b010  # sw/lw
    dut.mem_write.value = 1
    dut.mem_read.value = 0
    await RisingEdge(dut.clk)
    dut.mem_write.value = 0
    dut.mem_read.value = 1
    await RisingEdge(dut.clk)
    # TODO: assert dut.read_data.value == 0xDEADBEEF once implemented.
