"""Branch unit testbench — see docs/interface_spec.md §6."""

import random

import cocotb
from cocotb.triggers import Timer

MASK = (1 << 32) - 1

F3_BEQ = 0b000
F3_BNE = 0b001
F3_BLT = 0b100
F3_BGE = 0b101
F3_BLTU = 0b110
F3_BGEU = 0b111


def to_signed(x, width=32):
    x &= MASK
    return x - (1 << width) if x & (1 << (width - 1)) else x


def expected_branch(funct3, a, b):
    a &= MASK
    b &= MASK
    if funct3 == F3_BEQ:
        return a == b
    if funct3 == F3_BNE:
        return a != b
    if funct3 == F3_BLT:
        return to_signed(a) < to_signed(b)
    if funct3 == F3_BGE:
        return to_signed(a) >= to_signed(b)
    if funct3 == F3_BLTU:
        return a < b
    if funct3 == F3_BGEU:
        return a >= b
    raise ValueError(funct3)


async def drive(dut, rs1_data, rs2_data, funct3, pc, imm, is_branch, is_jal, is_jalr):
    dut.rs1_data.value = rs1_data & MASK
    dut.rs2_data.value = rs2_data & MASK
    dut.funct3.value = funct3
    dut.pc.value = pc & MASK
    dut.imm.value = imm & MASK
    dut.is_branch.value = is_branch
    dut.is_jal.value = is_jal
    dut.is_jalr.value = is_jalr
    await Timer(1, units="ns")


@cocotb.test()
async def test_branch_conditions_directed(dut):
    """One true case and one false case per funct3 condition."""
    cases = [
        (F3_BEQ, 5, 5, True),
        (F3_BEQ, 5, 6, False),
        (F3_BNE, 5, 6, True),
        (F3_BNE, 5, 5, False),
        (F3_BLT, 0xFFFFFFFF, 1, True),   # -1 < 1
        (F3_BLT, 1, 0xFFFFFFFF, False),  # 1 < -1 is false
        (F3_BGE, 1, 0xFFFFFFFF, True),   # 1 >= -1
        (F3_BGE, 0xFFFFFFFF, 1, False),  # -1 >= 1 is false
        (F3_BLTU, 1, 0xFFFFFFFF, True),  # unsigned: 1 < huge
        (F3_BLTU, 0xFFFFFFFF, 1, False),
        (F3_BGEU, 0xFFFFFFFF, 1, True),  # unsigned: huge >= 1
        (F3_BGEU, 1, 0xFFFFFFFF, False),
    ]
    for funct3, a, b, expect_taken in cases:
        await drive(dut, a, b, funct3, pc=0x100, imm=8,
                    is_branch=1, is_jal=0, is_jalr=0)
        assert int(dut.branch_taken.value) == (1 if expect_taken else 0), (
            f"funct3={funct3:#05b} a={a:#x} b={b:#x}: "
            f"got {int(dut.branch_taken.value)}, expected {int(expect_taken)}"
        )
        assert dut.target.value.integer == (0x100 + 8) & MASK


@cocotb.test()
async def test_branch_taken_zero_when_not_a_branch(dut):
    """branch_taken must be 0 whenever is_branch is deasserted, regardless of operands."""
    await drive(dut, 5, 5, F3_BEQ, pc=0, imm=4, is_branch=0, is_jal=1, is_jalr=0)
    assert int(dut.branch_taken.value) == 0

    await drive(dut, 5, 5, F3_BEQ, pc=0, imm=4, is_branch=0, is_jal=0, is_jalr=1)
    assert int(dut.branch_taken.value) == 0


@cocotb.test()
async def test_jal_target(dut):
    """jal: target = pc + imm, no masking."""
    await drive(dut, 0, 0, 0, pc=0x1000, imm=0x20, is_branch=0, is_jal=1, is_jalr=0)
    assert dut.target.value.integer == 0x1020

    # Negative (sign-extended) immediate, as the decoder would already have
    # produced for a backward jump.
    neg_imm = (-16) & MASK
    await drive(dut, 0, 0, 0, pc=0x1000, imm=neg_imm, is_branch=0, is_jal=1, is_jalr=0)
    assert dut.target.value.integer == (0x1000 - 16) & MASK


@cocotb.test()
async def test_jalr_target_masks_low_bit(dut):
    """jalr: target = (rs1_data + imm) & ~1 — low bit always cleared."""
    await drive(dut, rs1_data=0x2001, rs2_data=0, funct3=0, pc=0x500,
                imm=4, is_branch=0, is_jal=0, is_jalr=1)
    # 0x2001 + 4 = 0x2005 (odd) -> low bit cleared -> 0x2004
    assert dut.target.value.integer == 0x2004

    await drive(dut, rs1_data=0x30, rs2_data=0, funct3=0, pc=0x500,
                imm=0, is_branch=0, is_jal=0, is_jalr=1)
    assert dut.target.value.integer == 0x30  # already even, unchanged


@cocotb.test()
async def test_random_branch_conditions(dut):
    """Randomized sweep across all six conditions."""
    rng = random.Random(0xB12A)
    conds = [F3_BEQ, F3_BNE, F3_BLT, F3_BGE, F3_BLTU, F3_BGEU]
    for _ in range(200):
        funct3 = rng.choice(conds)
        a = rng.randint(0, MASK)
        b = rng.randint(0, MASK)
        await drive(dut, a, b, funct3, pc=0, imm=0, is_branch=1, is_jal=0, is_jalr=0)
        exp = expected_branch(funct3, a, b)
        got = int(dut.branch_taken.value)
        assert got == (1 if exp else 0), (
            f"funct3={funct3:#05b} a={a:#x} b={b:#x}: got {got}, expected {int(exp)}"
        )
