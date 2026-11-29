"""Control unit testbench — see docs/interface_spec.md §4.

The reference is RV32I_TABLE below: one row per RV32I instruction, written
independently of rtl/control.sv. Every opcode/funct3/funct7 combination
(2^17 of them) is driven and checked against it; anything not in the table
must leave every control signal low.
"""

import cocotb
from cocotb.triggers import Timer

# alu_op_e (nanonpu_pkg.sv)
ADD, SUB, AND, OR, XOR, SLT, SLTU, SLL, SRL, SRA = range(10)

OP_IMM = 0b0010011
OP = 0b0110011
LOAD = 0b0000011
STORE = 0b0100011
BRANCH = 0b1100011
JAL = 0b1101111
JALR = 0b1100111
LUI = 0b0110111
AUIPC = 0b0010111

SIGNALS = ("alu_op", "alu_src_b", "mem_read", "mem_write",
           "reg_write", "mem_to_reg", "branch", "jump")

ALL_LOW = dict(alu_op=ADD, alu_src_b=0, mem_read=0, mem_write=0,
               reg_write=0, mem_to_reg=0, branch=0, jump=0)

ANY = None  # funct3/funct7 field is not part of the encoding


def row(alu_op=ADD, alu_src_b=0, mem_read=0, mem_write=0,
        reg_write=0, mem_to_reg=0, branch=0, jump=0):
    return dict(alu_op=alu_op, alu_src_b=alu_src_b, mem_read=mem_read,
                mem_write=mem_write, reg_write=reg_write,
                mem_to_reg=mem_to_reg, branch=branch, jump=jump)


R = dict(reg_write=1)
I_ALU = dict(alu_src_b=1, reg_write=1)
LD = dict(alu_src_b=1, mem_read=1, reg_write=1, mem_to_reg=1)
ST = dict(alu_src_b=1, mem_write=1)
BR = dict(alu_op=SUB, branch=1)

# name: (opcode, funct3, funct7, expected signals)
RV32I_TABLE = {
    "lui":   (LUI,    ANY,   ANY,       row(**I_ALU)),
    "auipc": (AUIPC,  ANY,   ANY,       row(**I_ALU)),
    "jal":   (JAL,    ANY,   ANY,       row(reg_write=1, jump=1)),
    "jalr":  (JALR,   0b000, ANY,       row(alu_src_b=1, reg_write=1, jump=1)),
    "beq":   (BRANCH, 0b000, ANY,       row(**BR)),
    "bne":   (BRANCH, 0b001, ANY,       row(**BR)),
    "blt":   (BRANCH, 0b100, ANY,       row(**BR)),
    "bge":   (BRANCH, 0b101, ANY,       row(**BR)),
    "bltu":  (BRANCH, 0b110, ANY,       row(**BR)),
    "bgeu":  (BRANCH, 0b111, ANY,       row(**BR)),
    "lb":    (LOAD,   0b000, ANY,       row(**LD)),
    "lh":    (LOAD,   0b001, ANY,       row(**LD)),
    "lw":    (LOAD,   0b010, ANY,       row(**LD)),
    "lbu":   (LOAD,   0b100, ANY,       row(**LD)),
    "lhu":   (LOAD,   0b101, ANY,       row(**LD)),
    "sb":    (STORE,  0b000, ANY,       row(**ST)),
    "sh":    (STORE,  0b001, ANY,       row(**ST)),
    "sw":    (STORE,  0b010, ANY,       row(**ST)),
    "addi":  (OP_IMM, 0b000, ANY,       row(alu_op=ADD, **I_ALU)),
    "slti":  (OP_IMM, 0b010, ANY,       row(alu_op=SLT, **I_ALU)),
    "sltiu": (OP_IMM, 0b011, ANY,       row(alu_op=SLTU, **I_ALU)),
    "xori":  (OP_IMM, 0b100, ANY,       row(alu_op=XOR, **I_ALU)),
    "ori":   (OP_IMM, 0b110, ANY,       row(alu_op=OR, **I_ALU)),
    "andi":  (OP_IMM, 0b111, ANY,       row(alu_op=AND, **I_ALU)),
    "slli":  (OP_IMM, 0b001, 0b0000000, row(alu_op=SLL, **I_ALU)),
    "srli":  (OP_IMM, 0b101, 0b0000000, row(alu_op=SRL, **I_ALU)),
    "srai":  (OP_IMM, 0b101, 0b0100000, row(alu_op=SRA, **I_ALU)),
    "add":   (OP,     0b000, 0b0000000, row(alu_op=ADD, **R)),
    "sub":   (OP,     0b000, 0b0100000, row(alu_op=SUB, **R)),
    "sll":   (OP,     0b001, 0b0000000, row(alu_op=SLL, **R)),
    "slt":   (OP,     0b010, 0b0000000, row(alu_op=SLT, **R)),
    "sltu":  (OP,     0b011, 0b0000000, row(alu_op=SLTU, **R)),
    "xor":   (OP,     0b100, 0b0000000, row(alu_op=XOR, **R)),
    "srl":   (OP,     0b101, 0b0000000, row(alu_op=SRL, **R)),
    "sra":   (OP,     0b101, 0b0100000, row(alu_op=SRA, **R)),
    "or":    (OP,     0b110, 0b0000000, row(alu_op=OR, **R)),
    "and":   (OP,     0b111, 0b0000000, row(alu_op=AND, **R)),
}


def matches(field, want):
    return want is ANY or field == want


def expected(opcode, funct3, funct7):
    """Return (instruction name, expected signals) for one encoding."""
    hits = [(name, sig) for name, (op, f3, f7, sig) in RV32I_TABLE.items()
            if op == opcode and matches(funct3, f3) and matches(funct7, f7)]
    assert len(hits) <= 1, f"reference table overlaps: {[h[0] for h in hits]}"
    return hits[0] if hits else ("illegal", ALL_LOW)


async def drive(dut, opcode, funct3, funct7):
    dut.opcode.value = opcode
    dut.funct3.value = funct3
    dut.funct7.value = funct7
    await Timer(1, unit="ns")
    return {s: int(getattr(dut, s).value) for s in SIGNALS}


def check(got, opcode, funct3, funct7):
    name, want = expected(opcode, funct3, funct7)
    assert got == want, (
        f"{name} (opcode={opcode:07b} funct3={funct3:03b} funct7={funct7:07b}): "
        f"got {got}, expected {want}")


@cocotb.test()
async def test_every_rv32i_instruction(dut):
    """One readable check per RV32I table row (funct fields not in the encoding set to 0)."""
    for name, (op, f3, f7, want) in RV32I_TABLE.items():
        funct3 = 0 if f3 is ANY else f3
        funct7 = 0 if f7 is ANY else f7
        got = await drive(dut, op, funct3, funct7)
        assert got == want, f"{name}: got {got}, expected {want}"


@cocotb.test()
async def test_m_extension_and_reserved_are_inert(dut):
    """mul/div (funct7=0000001), bad shift funct7, reserved funct3 and unknown opcodes write nothing."""
    cases = [
        (OP, 0b000, 0b0000001),      # mul
        (OP, 0b100, 0b0000001),      # div
        (OP, 0b001, 0b0100000),      # sll with sub/sra funct7
        (OP_IMM, 0b001, 0b0100000),  # slli with srai funct7
        (OP_IMM, 0b101, 0b0000001),  # srli/srai with bad funct7
        (LOAD, 0b011, 0),            # ld (RV64)
        (LOAD, 0b110, 0),            # lwu (RV64)
        (STORE, 0b011, 0),           # sd (RV64)
        (BRANCH, 0b010, 0),
        (BRANCH, 0b011, 0),
        (JALR, 0b001, 0),
        (0b0001111, 0b000, 0),       # fence: no-op in this core
        (0b1110011, 0b000, 0),       # ecall/ebreak: handled at integration
        (0b0000000, 0b000, 0),
        (0b1111111, 0b111, 0b1111111),
    ]
    for op, f3, f7 in cases:
        got = await drive(dut, op, f3, f7)
        assert got == ALL_LOW, f"opcode={op:07b} funct3={f3:03b} funct7={f7:07b}: got {got}"


@cocotb.test()
async def test_exhaustive_opcode_funct3_funct7(dut):
    """All 128 x 8 x 128 opcode/funct3/funct7 combinations against RV32I_TABLE."""
    for opcode in range(128):
        for funct3 in range(8):
            for funct7 in range(128):
                got = await drive(dut, opcode, funct3, funct7)
                check(got, opcode, funct3, funct7)
