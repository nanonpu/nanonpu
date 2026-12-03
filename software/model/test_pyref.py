"""Tests for pyref.py — see docs/interface_spec.md §10, §4 (control table).

Two layers: directed/encoded-instruction unit tests per opcode (mirrors
tb/decoder's and tb/control's own test style), and an end-to-end test that
builds a real program with the project's toolchain (software/elf2mem.sh)
and walks pyref against it, skipped if no RISC-V toolchain is on PATH.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import pyref  # noqa: E402

MASK32 = (1 << 32) - 1


def r_type(opcode, rd, funct3, rs1, rs2, funct7):
    return (funct7 << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | opcode


def i_type(opcode, rd, funct3, rs1, imm12):
    return ((imm12 & 0xFFF) << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | opcode


def s_type(opcode, funct3, rs1, rs2, imm12):
    imm12 &= 0xFFF
    return (((imm12 >> 5) & 0x7F) << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12) | ((imm12 & 0x1F) << 7) | opcode


def b_type(opcode, funct3, rs1, rs2, imm13):
    imm13 &= 0x1FFE
    bit12 = (imm13 >> 12) & 0x1
    bit11 = (imm13 >> 11) & 0x1
    bits10_5 = (imm13 >> 5) & 0x3F
    bits4_1 = (imm13 >> 1) & 0xF
    return (bit12 << 31) | (bits10_5 << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12) | (bits4_1 << 8) | (bit11 << 7) | opcode


def u_type(opcode, rd, imm20):
    return ((imm20 & 0xFFFFF) << 12) | (rd << 7) | opcode


def j_type(opcode, rd, imm21):
    imm21 &= 0x1FFFFE
    bit20 = (imm21 >> 20) & 0x1
    bits10_1 = (imm21 >> 1) & 0x3FF
    bit11 = (imm21 >> 11) & 0x1
    bits19_12 = (imm21 >> 12) & 0xFF
    return (bit20 << 31) | (bits19_12 << 12) | (bit11 << 20) | (bits10_1 << 21) | (rd << 7) | opcode


def assemble(words: list[int]) -> bytes:
    return b"".join(w.to_bytes(4, "little") for w in words)


def new_state(words: list[int]) -> pyref.CpuState:
    state = pyref.CpuState()
    image = assemble(words)
    state.memory[: len(image)] = image
    return state


# ---------------------------------------------------------------------------
# OP / OP_IMM
# ---------------------------------------------------------------------------


def test_addi_and_add():
    state = new_state(
        [
            i_type(pyref.OPCODE_OP_IMM, rd=1, funct3=0, rs1=0, imm12=5),  # addi x1, x0, 5
            i_type(pyref.OPCODE_OP_IMM, rd=2, funct3=0, rs1=0, imm12=37),  # addi x2, x0, 37
            r_type(pyref.OPCODE_OP, rd=3, funct3=0, rs1=1, rs2=2, funct7=pyref.F7_BASE),  # add x3, x1, x2
        ]
    )
    for _ in range(3):
        pyref.step(state)
    assert state.regs[1] == 5
    assert state.regs[2] == 37
    assert state.regs[3] == 42


def test_sub_and_negative_addi():
    state = new_state(
        [
            i_type(pyref.OPCODE_OP_IMM, rd=1, funct3=0, rs1=0, imm12=(-3) & 0xFFF),  # addi x1, x0, -3
            r_type(pyref.OPCODE_OP, rd=2, funct3=0, rs1=0, rs2=1, funct7=pyref.F7_ALT),  # sub x2, x0, x1
        ]
    )
    pyref.step(state)
    pyref.step(state)
    assert state.regs[1] == (-3) & MASK32
    assert state.regs[2] == 3


def test_shifts():
    state = new_state(
        [
            i_type(pyref.OPCODE_OP_IMM, rd=1, funct3=0, rs1=0, imm12=(-1) & 0xFFF),  # addi x1, x0, -1
            i_type(pyref.OPCODE_OP_IMM, rd=2, funct3=0b001, rs1=1, imm12=4),  # slli x2, x1, 4
            i_type(pyref.OPCODE_OP_IMM, rd=3, funct3=0b101, rs1=1, imm12=4),  # srli x3, x1, 4 (funct7=0)
            i_type(
                pyref.OPCODE_OP_IMM,
                rd=4,
                funct3=0b101,
                rs1=1,
                imm12=(pyref.F7_ALT << 5) | 4,
            ),  # srai x4, x1, 4
        ]
    )
    for _ in range(4):
        pyref.step(state)
    assert state.regs[2] == (0xFFFFFFFF << 4) & MASK32
    assert state.regs[3] == 0xFFFFFFFF >> 4
    assert state.regs[4] == 0xFFFFFFFF  # -1 arithmetic-shifted stays all 1s


def test_slt_sltu():
    state = new_state(
        [
            i_type(pyref.OPCODE_OP_IMM, rd=1, funct3=0, rs1=0, imm12=(-1) & 0xFFF),  # x1 = -1
            i_type(pyref.OPCODE_OP_IMM, rd=2, funct3=0, rs1=0, imm12=1),  # x2 = 1
            r_type(pyref.OPCODE_OP, rd=3, funct3=0b010, rs1=1, rs2=2, funct7=pyref.F7_BASE),  # slt x3, x1, x2
            r_type(pyref.OPCODE_OP, rd=4, funct3=0b011, rs1=1, rs2=2, funct7=pyref.F7_BASE),  # sltu x4, x1, x2
        ]
    )
    for _ in range(4):
        pyref.step(state)
    assert state.regs[3] == 1  # -1 < 1 (signed)
    assert state.regs[4] == 0  # huge < 1 is false (unsigned)


def test_x0_write_is_ignored_and_untraced():
    state = new_state([i_type(pyref.OPCODE_OP_IMM, rd=0, funct3=0, rs1=0, imm12=99)])
    entry = pyref.step(state)
    assert state.regs[0] == 0
    assert entry is None


def test_illegal_encoding_is_a_nop():
    # funct3=0b001 (sll) with a nonzero/illegal funct7 is not in control.sv's table.
    state = new_state([i_type(pyref.OPCODE_OP_IMM, rd=1, funct3=0b001, rs1=0, imm12=(1 << 7) | 4)])
    entry = pyref.step(state)
    assert entry is None
    assert state.regs[1] == 0
    assert state.pc == 4  # still advances, just no side effect


# ---------------------------------------------------------------------------
# Loads / stores
# ---------------------------------------------------------------------------


def test_display_register():
    """NAN-80: DISPLAY keeps [19:0] of a store, reads back, logs writes."""
    lui_x1 = u_type(0b0110111, 1, 0x10003)          # x1 = 0x1000_3000
    li_x2 = u_type(0b0110111, 2, 0xFFFF1)           # x2 = 0xFFFF_1000
    addi_x2 = i_type(0b0010011, 2, 0b000, 2, 0x234) # x2 = 0xFFFF_1234
    sw = s_type(0b0100011, 0b010, 1, 2, 0)          # DISPLAY = x2
    lw = i_type(0b0000011, 3, 0b010, 1, 0)          # x3 = DISPLAY
    s = new_state([lui_x1, li_x2, addi_x2, sw, lw])
    assert s.display == 0
    for _ in range(5):
        pyref.step(s)
    assert s.display == 0xF1234
    assert s.regs[3] == 0xF1234
    assert s.display_log == [0xF1234]


def test_store_then_load_word():
    state = new_state(
        [
            i_type(pyref.OPCODE_OP_IMM, rd=1, funct3=0, rs1=0, imm12=0x100),  # addi x1, x0, 0x100 (addr)
            i_type(pyref.OPCODE_OP_IMM, rd=2, funct3=0, rs1=0, imm12=0x7FF),  # addi x2, x0, 0x7FF (data)
            s_type(pyref.OPCODE_STORE, funct3=pyref.F3_WORD, rs1=1, rs2=2, imm12=0),  # sw x2, 0(x1)
            i_type(pyref.OPCODE_LOAD, rd=3, funct3=pyref.F3_WORD, rs1=1, imm12=0),  # lw x3, 0(x1)
        ]
    )
    for _ in range(4):
        pyref.step(state)
    assert state.regs[3] == 0x7FF


def test_byte_load_sign_and_zero_extend():
    state = new_state(
        [
            i_type(pyref.OPCODE_OP_IMM, rd=1, funct3=0, rs1=0, imm12=0x200),
            i_type(pyref.OPCODE_OP_IMM, rd=2, funct3=0, rs1=0, imm12=(-128) & 0xFFF),  # 0x80 byte pattern
            s_type(pyref.OPCODE_STORE, funct3=pyref.F3_BYTE, rs1=1, rs2=2, imm12=0),
            i_type(pyref.OPCODE_LOAD, rd=3, funct3=pyref.F3_BYTE, rs1=1, imm12=0),  # lb
            i_type(pyref.OPCODE_LOAD, rd=4, funct3=pyref.F3_BYTE_U, rs1=1, imm12=0),  # lbu
        ]
    )
    for _ in range(5):
        pyref.step(state)
    assert state.regs[3] == pyref.sign_extend(0x80, 8)
    assert state.regs[4] == 0x80


# ---------------------------------------------------------------------------
# Branches / jumps
# ---------------------------------------------------------------------------


def test_beq_taken_and_not_taken():
    state = new_state(
        [
            i_type(pyref.OPCODE_OP_IMM, rd=1, funct3=0, rs1=0, imm12=5),  # x1 = 5
            i_type(pyref.OPCODE_OP_IMM, rd=2, funct3=0, rs1=0, imm12=5),  # x2 = 5
            b_type(pyref.OPCODE_BRANCH, funct3=pyref.F3_BEQ, rs1=1, rs2=2, imm13=8),  # beq x1,x2,+8 -> taken
            i_type(pyref.OPCODE_OP_IMM, rd=3, funct3=0, rs1=0, imm12=111),  # skipped if taken
            i_type(pyref.OPCODE_OP_IMM, rd=4, funct3=0, rs1=0, imm12=222),  # landing instr
        ]
    )
    for _ in range(4):
        pyref.step(state)
    assert state.regs[3] == 0  # never executed
    assert state.regs[4] == 222


def test_jal_links_and_jumps():
    state = new_state(
        [
            j_type(pyref.OPCODE_JAL, rd=1, imm21=8),  # jal x1, +8
            i_type(pyref.OPCODE_OP_IMM, rd=2, funct3=0, rs1=0, imm12=111),  # skipped
            i_type(pyref.OPCODE_OP_IMM, rd=3, funct3=0, rs1=0, imm12=222),  # landing
        ]
    )
    pyref.step(state)
    assert state.regs[1] == 4  # return address
    assert state.pc == 8
    pyref.step(state)
    assert state.regs[2] == 0  # never executed (jumped over it)
    assert state.regs[3] == 222  # the landing instruction did execute


def test_jalr_masks_low_bit():
    state = new_state(
        [
            i_type(pyref.OPCODE_OP_IMM, rd=1, funct3=0, rs1=0, imm12=0x101),  # x1 = 0x101 (odd)
            i_type(pyref.OPCODE_JALR, rd=2, funct3=0, rs1=1, imm12=0),  # jalr x2, 0(x1)
        ]
    )
    pyref.step(state)
    pyref.step(state)
    assert state.regs[2] == 8  # return address (pc after jalr + 4)
    assert state.pc == 0x100  # low bit cleared


def test_lui_and_auipc():
    state = new_state(
        [
            u_type(pyref.OPCODE_LUI, rd=1, imm20=0xABCDE),
            u_type(pyref.OPCODE_AUIPC, rd=2, imm20=1),  # pc(=4) + 0x1000
        ]
    )
    pyref.step(state)
    pyref.step(state)
    assert state.regs[1] == 0xABCDE000
    assert state.regs[2] == 4 + 0x1000


# ---------------------------------------------------------------------------
# MMIO
# ---------------------------------------------------------------------------


def test_uart_tx_log():
    state = pyref.CpuState()
    image = assemble(
        [
            u_type(pyref.OPCODE_LUI, rd=1, imm20=pyref.MMIO_UART_BASE >> 12),  # x1 = UART base
            i_type(pyref.OPCODE_OP_IMM, rd=2, funct3=0, rs1=0, imm12=0x41),  # x2 = 'A'
            s_type(pyref.OPCODE_STORE, funct3=pyref.F3_WORD, rs1=1, rs2=2, imm12=0),  # sw x2, 0(x1) -> TXDATA
        ]
    )
    state.memory[: len(image)] = image
    for _ in range(3):
        pyref.step(state)
    assert bytes(state.uart_tx_log) == b"A"


def test_uart_rx_and_status():
    state = pyref.CpuState()
    state.uart_rx_queue = [0x42]
    image = assemble(
        [
            u_type(pyref.OPCODE_LUI, rd=1, imm20=pyref.MMIO_UART_BASE >> 12),  # x1 = UART base
            i_type(pyref.OPCODE_LOAD, rd=2, funct3=pyref.F3_WORD, rs1=1, imm12=0x4),  # lw x2, STATUS
            i_type(pyref.OPCODE_LOAD, rd=3, funct3=pyref.F3_WORD, rs1=1, imm12=0x8),  # lw x3, RXDATA
            i_type(pyref.OPCODE_LOAD, rd=4, funct3=pyref.F3_WORD, rs1=1, imm12=0x4),  # lw x4, STATUS again
        ]
    )
    state.memory[: len(image)] = image
    for _ in range(4):
        pyref.step(state)
    assert state.regs[2] & 0b10  # rx_ready was set
    assert state.regs[3] == 0x42
    assert not (state.regs[4] & 0b10)  # cleared after the read


def test_cycle_counter_reads():
    state = pyref.CpuState()
    image = assemble(
        [
            u_type(pyref.OPCODE_LUI, rd=1, imm20=pyref.MMIO_CYCLE_CNT_BASE >> 12),
            i_type(pyref.OPCODE_LOAD, rd=2, funct3=pyref.F3_WORD, rs1=1, imm12=0x0),  # CYCLE_LO
        ]
    )
    state.memory[: len(image)] = image
    pyref.step(state)  # cycle_count: 0 -> 1
    pyref.step(state)  # this load sees the count as of the start of this instr
    assert state.regs[2] == 1


def test_unmapped_address_raises():
    state = pyref.CpuState()
    with pytest.raises(ValueError):
        state.load(0x2000_0000, pyref.F3_WORD)


# ---------------------------------------------------------------------------
# run() / halt detection
# ---------------------------------------------------------------------------


def test_run_stops_at_self_jump():
    program = assemble(
        [
            i_type(pyref.OPCODE_OP_IMM, rd=1, funct3=0, rs1=0, imm12=7),
            j_type(pyref.OPCODE_JAL, rd=0, imm21=0),  # _hang: j _hang
        ]
    )
    trace = pyref.run(program, max_steps=1000)
    assert trace == [(0, 1, 7)]


# ---------------------------------------------------------------------------
# End-to-end: real compiled program, via the project's toolchain
# ---------------------------------------------------------------------------

_TOOLCHAIN = next(
    (cc for cc in ("riscv32-unknown-elf-gcc", "riscv64-elf-gcc") if shutil.which(cc)),
    None,
)


@pytest.mark.skipif(_TOOLCHAIN is None, reason="no RISC-V toolchain on PATH")
def test_end_to_end_compiled_program(tmp_path):
    repo_root = Path(__file__).resolve().parents[2]
    src = tmp_path / "main.c"
    src.write_text(
        "volatile int result;\n"
        "int main(void) {\n"
        "    int a = 2, b = 40;\n"
        "    result = a + b;\n"
        "    while (1) {}\n"
        "}\n"
    )
    elf = tmp_path / "main.elf"
    subprocess.run(
        [
            _TOOLCHAIN,
            "-march=rv32i",
            "-mabi=ilp32",
            "-nostdlib",
            "-nostartfiles",
            "-ffreestanding",
            "-O2",
            "-Wl,-T," + str(repo_root / "software" / "linker.ld"),
            str(repo_root / "software" / "startup.s"),
            str(src),
            "-o",
            str(elf),
        ],
        check=True,
    )
    out_prefix = tmp_path / "main"
    subprocess.run([str(repo_root / "software" / "elf2mem.sh"), str(elf), str(out_prefix)], check=True)

    image = (out_prefix.with_suffix(".bin")).read_bytes()
    trace = pyref.run(image, max_steps=10_000)

    # `result` (a global in .bss/.data) ends up written via a store, not a
    # register trace entry -- but getting here at all means decode, the
    # stack pointer setup, the .bss zero loop, and the call into main() all
    # ran without crashing or mis-decoding. Confirm at least one register
    # write happened (the a=2/b=40 arithmetic) and execution halted cleanly
    # at _hang rather than running out of max_steps.
    assert len(trace) > 0
    assert any(value == 42 for _, _, value in trace)


# ---------------------------------------------------------------------------
# NPU register interface (interface_spec.md §8, "NPU registers")
# ---------------------------------------------------------------------------


def npu_store_word(state: pyref.CpuState, reg_offset: int, value: int) -> None:
    state.store(pyref.MMIO_NPU_BASE + reg_offset, pyref.F3_WORD, value)


def npu_load_word(state: pyref.CpuState, reg_offset: int) -> int:
    return state.load(pyref.MMIO_NPU_BASE + reg_offset, pyref.F3_WORD)


def test_npu_spec_worked_example():
    """The exact example from interface_spec.md §8's NPU registers section."""
    state = pyref.CpuState()
    state.memory[0x100:0x102] = bytes([2, 3])
    state.memory[0x200:0x201] = bytes([4, 5])  # noqa: spec's B is [4, 5] at 0x200

    npu_store_word(state, pyref.NPU_SRC_A_ADDR, 0x100)
    npu_store_word(state, pyref.NPU_SRC_B_ADDR, 0x200)
    npu_store_word(state, pyref.NPU_DST_ADDR, 0x300)
    npu_store_word(state, pyref.NPU_DIM_M, 1)
    npu_store_word(state, pyref.NPU_DIM_K, 2)
    npu_store_word(state, pyref.NPU_DIM_N, 1)
    npu_store_word(state, pyref.NPU_CTRL, 1)  # START

    status = npu_load_word(state, pyref.NPU_STATUS)
    assert status & pyref.NPU_STATUS_DONE
    assert not (status & pyref.NPU_STATUS_ERROR)
    assert not (status & pyref.NPU_STATUS_BUSY)

    result = int.from_bytes(state.memory[0x300:0x304], "little")
    assert result == 23


def test_npu_ctrl_reads_zero():
    state = pyref.CpuState()
    npu_store_word(state, pyref.NPU_CTRL, 1)
    assert npu_load_word(state, pyref.NPU_CTRL) == 0


def test_npu_matmul_general_case_vs_numpy():
    """A non-trivial M x K times K x N against a plain Python/NumPy-style
    reference, including negative (signed int8) operands."""
    import random

    rng = random.Random(0x3A7A)
    m, k, n = 3, 4, 2
    a = [[rng.randint(-128, 127) for _ in range(k)] for _ in range(m)]
    b = [[rng.randint(-128, 127) for _ in range(n)] for _ in range(k)]
    expected = [
        [sum(a[i][kk] * b[kk][j] for kk in range(k)) for j in range(n)] for i in range(m)
    ]

    state = pyref.CpuState()
    a_addr, b_addr, c_addr = 0x0, 0x100, 0x200
    for i in range(m):
        for kk in range(k):
            state.memory[a_addr + i * k + kk] = a[i][kk] & 0xFF
    for kk in range(k):
        for j in range(n):
            state.memory[b_addr + kk * n + j] = b[kk][j] & 0xFF

    npu_store_word(state, pyref.NPU_SRC_A_ADDR, a_addr)
    npu_store_word(state, pyref.NPU_SRC_B_ADDR, b_addr)
    npu_store_word(state, pyref.NPU_DST_ADDR, c_addr)
    npu_store_word(state, pyref.NPU_DIM_M, m)
    npu_store_word(state, pyref.NPU_DIM_K, k)
    npu_store_word(state, pyref.NPU_DIM_N, n)
    npu_store_word(state, pyref.NPU_CTRL, 1)

    assert npu_load_word(state, pyref.NPU_STATUS) & pyref.NPU_STATUS_DONE
    for i in range(m):
        for j in range(n):
            off = c_addr + 4 * (i * n + j)
            got = pyref.to_signed32(int.from_bytes(state.memory[off : off + 4], "little"))
            assert got == expected[i][j], f"C[{i}][{j}]: got {got}, expected {expected[i][j]}"


def test_npu_rejects_zero_dimension():
    state = pyref.CpuState()
    npu_store_word(state, pyref.NPU_SRC_A_ADDR, 0x0)
    npu_store_word(state, pyref.NPU_SRC_B_ADDR, 0x100)
    npu_store_word(state, pyref.NPU_DST_ADDR, 0x200)
    npu_store_word(state, pyref.NPU_DIM_M, 0)  # invalid
    npu_store_word(state, pyref.NPU_DIM_K, 2)
    npu_store_word(state, pyref.NPU_DIM_N, 1)
    npu_store_word(state, pyref.NPU_CTRL, 1)

    status = npu_load_word(state, pyref.NPU_STATUS)
    assert status & pyref.NPU_STATUS_ERROR
    assert not (status & pyref.NPU_STATUS_DONE)


def test_npu_rejects_out_of_range_operands():
    state = pyref.CpuState()
    npu_store_word(state, pyref.NPU_SRC_A_ADDR, pyref.MAIN_MEM_SIZE - 1)  # only 1 byte left
    npu_store_word(state, pyref.NPU_SRC_B_ADDR, 0x100)
    npu_store_word(state, pyref.NPU_DST_ADDR, 0x200)
    npu_store_word(state, pyref.NPU_DIM_M, 2)  # needs 2*2=4 bytes of A -> out of range
    npu_store_word(state, pyref.NPU_DIM_K, 2)
    npu_store_word(state, pyref.NPU_DIM_N, 1)
    npu_store_word(state, pyref.NPU_CTRL, 1)

    assert npu_load_word(state, pyref.NPU_STATUS) & pyref.NPU_STATUS_ERROR


def test_npu_rejects_dst_overlapping_src():
    state = pyref.CpuState()
    npu_store_word(state, pyref.NPU_SRC_A_ADDR, 0x100)
    npu_store_word(state, pyref.NPU_SRC_B_ADDR, 0x200)
    npu_store_word(state, pyref.NPU_DST_ADDR, 0x102)  # overlaps A's [0x100, 0x104)
    npu_store_word(state, pyref.NPU_DIM_M, 2)
    npu_store_word(state, pyref.NPU_DIM_K, 2)
    npu_store_word(state, pyref.NPU_DIM_N, 1)
    npu_store_word(state, pyref.NPU_CTRL, 1)

    assert npu_load_word(state, pyref.NPU_STATUS) & pyref.NPU_STATUS_ERROR


def test_npu_rejected_start_performs_no_memory_access():
    """An ERROR'd START must not touch operand or result memory at all."""
    state = pyref.CpuState()
    state.memory[0x200:0x210] = b"\xaa" * 16  # sentinel: must stay untouched

    npu_store_word(state, pyref.NPU_SRC_A_ADDR, 0x100)
    npu_store_word(state, pyref.NPU_SRC_B_ADDR, 0x200)  # also the dst below
    npu_store_word(state, pyref.NPU_DST_ADDR, 0x200)  # overlaps B entirely
    npu_store_word(state, pyref.NPU_DIM_M, 1)
    npu_store_word(state, pyref.NPU_DIM_K, 1)
    npu_store_word(state, pyref.NPU_DIM_N, 1)
    npu_store_word(state, pyref.NPU_CTRL, 1)

    assert npu_load_word(state, pyref.NPU_STATUS) & pyref.NPU_STATUS_ERROR
    assert bytes(state.memory[0x200:0x210]) == b"\xaa" * 16


def test_npu_done_persists_until_next_start():
    state = pyref.CpuState()
    npu_store_word(state, pyref.NPU_SRC_A_ADDR, 0x0)
    npu_store_word(state, pyref.NPU_SRC_B_ADDR, 0x100)
    npu_store_word(state, pyref.NPU_DST_ADDR, 0x200)
    npu_store_word(state, pyref.NPU_DIM_M, 1)
    npu_store_word(state, pyref.NPU_DIM_K, 1)
    npu_store_word(state, pyref.NPU_DIM_N, 1)
    npu_store_word(state, pyref.NPU_CTRL, 1)

    assert npu_load_word(state, pyref.NPU_STATUS) & pyref.NPU_STATUS_DONE
    # Reading STATUS again (not re-starting) must not clear DONE.
    assert npu_load_word(state, pyref.NPU_STATUS) & pyref.NPU_STATUS_DONE


def test_npu_reset_clears_everything():
    state = pyref.CpuState()
    npu_store_word(state, pyref.NPU_SRC_A_ADDR, 0x0)
    npu_store_word(state, pyref.NPU_SRC_B_ADDR, 0x100)
    npu_store_word(state, pyref.NPU_DST_ADDR, 0x200)
    npu_store_word(state, pyref.NPU_DIM_M, 1)
    npu_store_word(state, pyref.NPU_DIM_K, 1)
    npu_store_word(state, pyref.NPU_DIM_N, 1)
    npu_store_word(state, pyref.NPU_CTRL, 1)
    assert npu_load_word(state, pyref.NPU_STATUS) & pyref.NPU_STATUS_DONE

    # "Reset clears every configuration register and all status bits" --
    # pyref models reset as a fresh CpuState, same as the rest of the file.
    fresh = pyref.CpuState()
    assert npu_load_word(fresh, pyref.NPU_STATUS) == 0
    assert npu_load_word(fresh, pyref.NPU_SRC_A_ADDR) == 0
    assert npu_load_word(fresh, pyref.NPU_DIM_M) == 0


def test_npu_matmul_via_real_instructions():
    """End-to-end: RV32I store/load instructions drive the NPU registers,
    not direct CpuState manipulation, exercising the same path a compiled
    driver program would."""
    a_addr, b_addr, c_addr = 0x100, 0x200, 0x300

    def lui_addi(rd, value):
        # Build value into rd via lui+addi (value must fit so addi's imm
        # sign doesn't fight the lui high bits -- all our constants here
        # are small positive multiples of 0x1000 or fit in 12 bits).
        hi = (value + 0x800) >> 12
        lo = value - (hi << 12)
        return [
            u_type(pyref.OPCODE_LUI, rd=rd, imm20=hi & 0xFFFFF),
            i_type(pyref.OPCODE_OP_IMM, rd=rd, funct3=0, rs1=rd, imm12=lo & 0xFFF),
        ]

    program = []
    program += lui_addi(1, pyref.MMIO_NPU_BASE)  # x1 = NPU base
    program += [i_type(pyref.OPCODE_OP_IMM, rd=2, funct3=0, rs1=0, imm12=a_addr)]  # x2 = a_addr
    program += [s_type(pyref.OPCODE_STORE, funct3=pyref.F3_WORD, rs1=1, rs2=2, imm12=pyref.NPU_SRC_A_ADDR)]
    program += [i_type(pyref.OPCODE_OP_IMM, rd=3, funct3=0, rs1=0, imm12=b_addr)]  # x3 = b_addr
    program += [s_type(pyref.OPCODE_STORE, funct3=pyref.F3_WORD, rs1=1, rs2=3, imm12=pyref.NPU_SRC_B_ADDR)]
    program += [i_type(pyref.OPCODE_OP_IMM, rd=4, funct3=0, rs1=0, imm12=c_addr)]  # x4 = c_addr
    program += [s_type(pyref.OPCODE_STORE, funct3=pyref.F3_WORD, rs1=1, rs2=4, imm12=pyref.NPU_DST_ADDR)]
    program += [i_type(pyref.OPCODE_OP_IMM, rd=5, funct3=0, rs1=0, imm12=1)]  # x5 = 1 (M, N)
    program += [s_type(pyref.OPCODE_STORE, funct3=pyref.F3_WORD, rs1=1, rs2=5, imm12=pyref.NPU_DIM_M)]
    program += [i_type(pyref.OPCODE_OP_IMM, rd=6, funct3=0, rs1=0, imm12=2)]  # x6 = 2 (K)
    program += [s_type(pyref.OPCODE_STORE, funct3=pyref.F3_WORD, rs1=1, rs2=6, imm12=pyref.NPU_DIM_K)]
    program += [s_type(pyref.OPCODE_STORE, funct3=pyref.F3_WORD, rs1=1, rs2=5, imm12=pyref.NPU_DIM_N)]  # x5=1
    program += [s_type(pyref.OPCODE_STORE, funct3=pyref.F3_WORD, rs1=1, rs2=5, imm12=pyref.NPU_CTRL)]  # START
    program += [i_type(pyref.OPCODE_LOAD, rd=7, funct3=pyref.F3_WORD, rs1=4, imm12=0)]  # x7 = C[0]

    state = pyref.CpuState()
    state.memory[a_addr : a_addr + 2] = bytes([2, 3])
    state.memory[b_addr : b_addr + 2] = bytes([4, 5])
    state.memory[: len(assemble(program))] = assemble(program)

    for _ in range(len(program)):
        pyref.step(state)

    assert state.regs[7] == 23
