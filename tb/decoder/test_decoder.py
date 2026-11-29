"""Decoder testbench — see docs/interface_spec.md §3.

Builds concrete RV32I instruction words for one instruction of each of the
six formats (R/I/S/B/U/J), decodes them, and checks every output field
against a hand-computed expected value (fields + sign-extended immediate).
"""

import random

import cocotb
from cocotb.triggers import Timer

MASK32 = (1 << 32) - 1

FMT_R, FMT_I, FMT_S, FMT_B, FMT_U, FMT_J = range(6)

OPCODE_LOAD = 0b0000011
OPCODE_STORE = 0b0100011
OPCODE_OP_IMM = 0b0010011
OPCODE_OP = 0b0110011
OPCODE_LUI = 0b0110111
OPCODE_AUIPC = 0b0010111
OPCODE_JAL = 0b1101111
OPCODE_JALR = 0b1100111
OPCODE_BRANCH = 0b1100011


def sext(value, bits):
    """Sign-extend a `bits`-wide field to a full 32-bit Python int."""
    value &= (1 << bits) - 1
    if value & (1 << (bits - 1)):
        value -= 1 << bits
    return value & MASK32


def r_type(opcode, rd, funct3, rs1, rs2, funct7):
    return (funct7 << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | opcode


def i_type(opcode, rd, funct3, rs1, imm12):
    imm12 &= 0xFFF
    return (imm12 << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | opcode


def s_type(opcode, funct3, rs1, rs2, imm12):
    imm12 &= 0xFFF
    imm_11_5 = (imm12 >> 5) & 0x7F
    imm_4_0 = imm12 & 0x1F
    return (imm_11_5 << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12) | (imm_4_0 << 7) | opcode


def b_type(opcode, funct3, rs1, rs2, imm13):
    # imm13's bit 0 is always 0 (branch offsets are 2-byte aligned).
    imm13 &= 0x1FFE
    bit12 = (imm13 >> 12) & 0x1
    bit11 = (imm13 >> 11) & 0x1
    bits10_5 = (imm13 >> 5) & 0x3F
    bits4_1 = (imm13 >> 1) & 0xF
    return ((bit12 << 31) | (bits10_5 << 25) | (rs2 << 20) | (rs1 << 15) |
            (funct3 << 12) | (bits4_1 << 8) | (bit11 << 7) | opcode)


def u_type(opcode, rd, imm20):
    imm20 &= 0xFFFFF
    return (imm20 << 12) | (rd << 7) | opcode


def j_type(opcode, rd, imm21):
    # imm21's bit 0 is always 0 (jump offsets are 2-byte aligned).
    imm21 &= 0x1FFFFE
    bit20 = (imm21 >> 20) & 0x1
    bits10_1 = (imm21 >> 1) & 0x3FF
    bit11 = (imm21 >> 11) & 0x1
    bits19_12 = (imm21 >> 12) & 0xFF
    return (bit20 << 31) | (bits19_12 << 12) | (bit11 << 20) | (bits10_1 << 21) | (rd << 7) | opcode


async def decode(dut, instr):
    dut.instr.value = instr & MASK32
    await Timer(1, units="ns")


def check_common(dut, instr, exp_rd=None, exp_rs1=None, exp_rs2=None,
                  exp_funct3=None, exp_funct7=None):
    assert dut.opcode.value.integer == (instr & 0x7F)
    if exp_rd is not None:
        assert dut.rd.value.integer == exp_rd, f"rd: got {dut.rd.value.integer}, expected {exp_rd}"
    if exp_funct3 is not None:
        assert dut.funct3.value.integer == exp_funct3
    if exp_rs1 is not None:
        assert dut.rs1.value.integer == exp_rs1
    if exp_rs2 is not None:
        assert dut.rs2.value.integer == exp_rs2
    if exp_funct7 is not None:
        assert dut.funct7.value.integer == exp_funct7


@cocotb.test()
async def test_r_type(dut):
    """add x5, x6, x7 — opcode/rd/rs1/rs2/funct3/funct7 and fmt=FMT_R."""
    instr = r_type(OPCODE_OP, rd=5, funct3=0b000, rs1=6, rs2=7, funct7=0b0000000)
    await decode(dut, instr)
    check_common(dut, instr, exp_rd=5, exp_rs1=6, exp_rs2=7, exp_funct3=0, exp_funct7=0)
    assert dut.fmt.value.integer == FMT_R


@cocotb.test()
async def test_i_type_positive_and_negative(dut):
    """addi — both a positive and a negative (sign-extended) immediate."""
    instr = i_type(OPCODE_OP_IMM, rd=10, funct3=0b000, rs1=11, imm12=5)
    await decode(dut, instr)
    check_common(dut, instr, exp_rd=10, exp_rs1=11, exp_funct3=0)
    assert dut.fmt.value.integer == FMT_I
    assert dut.imm.value.integer == 5

    instr = i_type(OPCODE_OP_IMM, rd=10, funct3=0b000, rs1=11, imm12=-1)
    await decode(dut, instr)
    assert dut.imm.value.integer == MASK32  # -1 sign-extended is all ones
    assert dut.fmt.value.integer == FMT_I

    # jalr and load also decode as FMT_I.
    instr = i_type(OPCODE_JALR, rd=1, funct3=0b000, rs1=2, imm12=4)
    await decode(dut, instr)
    assert dut.fmt.value.integer == FMT_I
    assert dut.imm.value.integer == 4

    instr = i_type(OPCODE_LOAD, rd=3, funct3=0b010, rs1=4, imm12=-8)
    await decode(dut, instr)
    assert dut.fmt.value.integer == FMT_I
    assert dut.imm.value.integer == sext(-8, 12)


@cocotb.test()
async def test_s_type(dut):
    """sw — imm split across instr[31:25]/instr[11:7], sign-extended."""
    instr = s_type(OPCODE_STORE, funct3=0b010, rs1=8, rs2=9, imm12=-20)
    await decode(dut, instr)
    check_common(dut, instr, exp_rs1=8, exp_rs2=9, exp_funct3=0b010)
    assert dut.fmt.value.integer == FMT_S
    assert dut.imm.value.integer == sext(-20, 12)


@cocotb.test()
async def test_b_type(dut):
    """beq — 13-bit imm (bit 0 implicitly 0), sign-extended."""
    instr = b_type(OPCODE_BRANCH, funct3=0b000, rs1=1, rs2=2, imm13=-16)
    await decode(dut, instr)
    check_common(dut, instr, exp_rs1=1, exp_rs2=2, exp_funct3=0)
    assert dut.fmt.value.integer == FMT_B
    assert dut.imm.value.integer == sext(-16, 13)

    instr = b_type(OPCODE_BRANCH, funct3=0b001, rs1=3, rs2=4, imm13=100)
    await decode(dut, instr)
    assert dut.imm.value.integer == 100


@cocotb.test()
async def test_u_type(dut):
    """lui — top 20 bits placed directly, low 12 bits zero."""
    instr = u_type(OPCODE_LUI, rd=15, imm20=0xABCDE)
    await decode(dut, instr)
    check_common(dut, instr, exp_rd=15)
    assert dut.fmt.value.integer == FMT_U
    assert dut.imm.value.integer == (0xABCDE << 12) & MASK32

    instr = u_type(OPCODE_AUIPC, rd=16, imm20=0x12345)
    await decode(dut, instr)
    assert dut.fmt.value.integer == FMT_U
    assert dut.imm.value.integer == (0x12345 << 12) & MASK32


@cocotb.test()
async def test_j_type(dut):
    """jal — 21-bit imm (bit 0 implicitly 0), sign-extended."""
    instr = j_type(OPCODE_JAL, rd=1, imm21=-2048)
    await decode(dut, instr)
    check_common(dut, instr, exp_rd=1)
    assert dut.fmt.value.integer == FMT_J
    assert dut.imm.value.integer == sext(-2048, 21)

    instr = j_type(OPCODE_JAL, rd=2, imm21=4094)
    await decode(dut, instr)
    assert dut.imm.value.integer == 4094


@cocotb.test()
async def test_random_i_and_s_immediates(dut):
    """Randomized sweep of I-type and S-type immediates against sext()."""
    rng = random.Random(0xDEC0DE)
    for _ in range(100):
        imm12 = rng.randint(-2048, 2047)
        rd = rng.randint(0, 31)
        rs1 = rng.randint(0, 31)
        instr = i_type(OPCODE_OP_IMM, rd=rd, funct3=0, rs1=rs1, imm12=imm12)
        await decode(dut, instr)
        assert dut.imm.value.integer == sext(imm12, 12)
        assert dut.rd.value.integer == rd
        assert dut.rs1.value.integer == rs1

    for _ in range(100):
        imm12 = rng.randint(-2048, 2047)
        rs1 = rng.randint(0, 31)
        rs2 = rng.randint(0, 31)
        instr = s_type(OPCODE_STORE, funct3=0b010, rs1=rs1, rs2=rs2, imm12=imm12)
        await decode(dut, instr)
        assert dut.imm.value.integer == sext(imm12, 12)
        assert dut.rs1.value.integer == rs1
        assert dut.rs2.value.integer == rs2
