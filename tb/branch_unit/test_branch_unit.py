"""Branch unit testbench — see docs/interface_spec.md §6. TODO(week 1): fill in."""

import cocotb
from cocotb.triggers import Timer


@cocotb.test()
async def test_branch_equal_placeholder(dut):
    """Placeholder: beq with equal operands should eventually assert branch_taken."""
    dut.rs1_data.value = 5
    dut.rs2_data.value = 5
    dut.funct3.value = 0b000  # beq
    dut.pc.value = 0
    dut.imm.value = 8
    dut.is_branch.value = 1
    dut.is_jal.value = 0
    dut.is_jalr.value = 0
    await Timer(1, units="ns")
    # TODO: assert dut.branch_taken.value == 1 once beq is implemented.
