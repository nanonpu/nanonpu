"""Decoder testbench — see docs/interface_spec.md §3. TODO(week 1): one vector per RV32I instr."""

import cocotb
from cocotb.triggers import Timer


@cocotb.test()
async def test_decoder_fields_placeholder(dut):
    """Placeholder: decode a NOP (addi x0, x0, 0) and check the fixed fields."""
    dut.instr.value = 0x00000013  # addi x0, x0, 0
    await Timer(1, units="ns")
    assert dut.opcode.value == 0b0010011
    # TODO: check rd/funct3/rs1/imm, then sweep every RV32I opcode/format.
