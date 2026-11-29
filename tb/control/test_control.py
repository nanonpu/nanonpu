"""Control unit testbench — see docs/interface_spec.md §4. TODO(week 1): full instruction table."""

import cocotb
from cocotb.triggers import Timer


@cocotb.test()
async def test_control_nop_placeholder(dut):
    """Placeholder: opcode for ADDI should assert reg_write, nothing else."""
    dut.opcode.value = 0b0010011  # OP-IMM
    dut.funct3.value = 0
    dut.funct7.value = 0
    await Timer(1, units="ns")
    # TODO: assert dut.reg_write.value == 1 once the control table is implemented.
