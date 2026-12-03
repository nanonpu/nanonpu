"""RV32I reference model (software interpreter) — see docs/interface_spec.md
§10, §8 (MMIO) and docs/prd.md FR-06, FR-08.

Interprets the full RV32I base integer ISA that rtl/control.sv recognizes
(interface_spec.md §4's opcode/funct3/funct7 table) plus the MMIO register
window (UART TXDATA/STATUS/RXDATA + 64-bit cycle counter + the NPU register
block, §8), so an RTL simulation's register-write trace can be diffed
against this model instruction-by-instruction. An encoding control.sv
doesn't recognize is a silent NOP here too (pc+4, no side effects) — the
same thing real hardware does, not a crash.

The NPU register block (§8's "NPU registers" table) runs the matmul
synchronously the instant a valid START is written, rather than modeling
busy-for-N-cycles timing -- the same "infinitely fast" convention already
used for the UART (tx_busy is always 0 here too). The point (FR-08) is
letting the compiler and the hand-written driver validate their logic
against something before real NPU RTL exists, not cycle-accurate timing.

Scope: this models the project's own ISA + MMIO contract, not the official
riscv-tests harness's tohost/fromhost convention — NAN-58 adapts that
separately when it integrates the official architectural test suite.
"""

from dataclasses import dataclass, field

MASK32 = (1 << 32) - 1

# ---------------------------------------------------------------------------
# nanonpu_pkg.sv's opcode/funct3 constants — kept in sync with that file.
# ---------------------------------------------------------------------------
OPCODE_OP_IMM = 0b0010011
OPCODE_OP = 0b0110011
OPCODE_LOAD = 0b0000011
OPCODE_STORE = 0b0100011
OPCODE_BRANCH = 0b1100011
OPCODE_JAL = 0b1101111
OPCODE_JALR = 0b1100111
OPCODE_LUI = 0b0110111
OPCODE_AUIPC = 0b0010111

F3_BEQ, F3_BNE, F3_BLT, F3_BGE, F3_BLTU, F3_BGEU = 0b000, 0b001, 0b100, 0b101, 0b110, 0b111
F3_BYTE, F3_HALF, F3_WORD, F3_BYTE_U, F3_HALF_U = 0b000, 0b001, 0b010, 0b100, 0b101

F7_BASE = 0b0000000
F7_ALT = 0b0100000  # sub, sra, srai

# interface_spec.md §8's address map.
MAIN_MEM_BASE = 0x0000_0000
MAIN_MEM_SIZE = 0x0001_0000
MMIO_UART_BASE = 0x1000_0000
MMIO_UART_SIZE = 0x0000_0010
MMIO_CYCLE_CNT_BASE = 0x1000_1000
MMIO_CYCLE_CNT_SIZE = 0x0000_0008
MMIO_NPU_BASE = 0x1000_2000
MMIO_NPU_SIZE = 0x0000_0020
MMIO_DISPLAY_BASE = 0x1000_3000  # NAN-80 7-segment DISPLAY register
MMIO_DISPLAY_SIZE = 0x0000_0004

# NPU register offsets within MMIO_NPU_BASE (interface_spec.md §8, "NPU
# registers" — proposed in NAN-64).
NPU_CTRL = 0x00
NPU_STATUS = 0x04
NPU_SRC_A_ADDR = 0x08
NPU_SRC_B_ADDR = 0x0C
NPU_DST_ADDR = 0x10
NPU_DIM_M = 0x14
NPU_DIM_K = 0x18
NPU_DIM_N = 0x1C

NPU_STATUS_DONE = 0b001
NPU_STATUS_BUSY = 0b010
NPU_STATUS_ERROR = 0b100

RESET_PC = 0x0000_0000


def sign_extend(value: int, bits: int) -> int:
    """Reinterpret the low `bits` bits of `value` as signed, return as a
    32-bit two's-complement value (the Python-int equivalent of
    SystemVerilog's $signed() on a sign-extension)."""
    value &= (1 << bits) - 1
    if value & (1 << (bits - 1)):
        value -= 1 << bits
    return value & MASK32


def to_signed32(value: int) -> int:
    value &= MASK32
    return value - (1 << 32) if value & 0x8000_0000 else value


def to_signed8(value: int) -> int:
    value &= 0xFF
    return value - 256 if value & 0x80 else value


# ---------------------------------------------------------------------------
# Decode — mirrors rtl/decoder.sv's bit slices and immediate assembly
# exactly (interface_spec.md §3), so this is the same contract the RTL
# decoder implements, not an independently-invented one.
# ---------------------------------------------------------------------------


@dataclass
class Decoded:
    instr: int
    opcode: int
    rd: int
    funct3: int
    rs1: int
    rs2: int
    funct7: int


def decode(instr: int) -> Decoded:
    return Decoded(
        instr=instr,
        opcode=instr & 0x7F,
        rd=(instr >> 7) & 0x1F,
        funct3=(instr >> 12) & 0x7,
        rs1=(instr >> 15) & 0x1F,
        rs2=(instr >> 20) & 0x1F,
        funct7=(instr >> 25) & 0x7F,
    )


def imm_i(instr: int) -> int:
    return sign_extend((instr >> 20) & 0xFFF, 12)


def imm_s(instr: int) -> int:
    hi = (instr >> 25) & 0x7F
    lo = (instr >> 7) & 0x1F
    return sign_extend((hi << 5) | lo, 12)


def imm_b(instr: int) -> int:
    bit12 = (instr >> 31) & 0x1
    bit11 = (instr >> 7) & 0x1
    bits10_5 = (instr >> 25) & 0x3F
    bits4_1 = (instr >> 8) & 0xF
    raw = (bit12 << 12) | (bit11 << 11) | (bits10_5 << 5) | (bits4_1 << 1)
    return sign_extend(raw, 13)


def imm_u(instr: int) -> int:
    return instr & 0xFFFFF000


def imm_j(instr: int) -> int:
    bit20 = (instr >> 31) & 0x1
    bits19_12 = (instr >> 12) & 0xFF
    bit11 = (instr >> 20) & 0x1
    bits10_1 = (instr >> 21) & 0x3FF
    raw = (bit20 << 20) | (bits19_12 << 12) | (bit11 << 11) | (bits10_1 << 1)
    return sign_extend(raw, 21)


# ---------------------------------------------------------------------------
# CPU + MMIO state
# ---------------------------------------------------------------------------


@dataclass
class CpuState:
    regs: list[int] = field(default_factory=lambda: [0] * 32)
    pc: int = RESET_PC
    memory: bytearray = field(default_factory=lambda: bytearray(MAIN_MEM_SIZE))
    cycle_count: int = 0

    # UART model: infinitely fast (tx_busy is always 0 here — this is a
    # register-level reference model, not a bit-timing one). uart_tx_log
    # collects every byte written to TXDATA, in order; uart_rx_queue is
    # fed externally (by a test) to simulate bytes arriving over RX.
    uart_tx_log: bytearray = field(default_factory=bytearray)
    uart_rx_queue: list = field(default_factory=list)

    # DISPLAY register (NAN-80): [15:0] four hex digits, [19:16] enables.
    # display_log records every value written, in order.
    display: int = 0
    display_log: list = field(default_factory=list)

    # NPU config registers (R/W) and status bits (interface_spec.md §8).
    npu_src_a_addr: int = 0
    npu_src_b_addr: int = 0
    npu_dst_addr: int = 0
    npu_dim_m: int = 0
    npu_dim_k: int = 0
    npu_dim_n: int = 0
    npu_busy: bool = False
    npu_done: bool = False
    npu_error: bool = False

    def write_reg(self, rd: int, value: int) -> int:
        value &= MASK32
        if rd != 0:
            self.regs[rd] = value
        return value

    def read_reg(self, rd: int) -> int:
        return 0 if rd == 0 else self.regs[rd]

    # -- memory / MMIO -------------------------------------------------

    def load(self, addr: int, funct3: int) -> int:
        addr &= MASK32
        if MAIN_MEM_BASE <= addr < MAIN_MEM_BASE + MAIN_MEM_SIZE:
            return self._load_main_mem(addr, funct3)
        if MMIO_UART_BASE <= addr < MMIO_UART_BASE + MMIO_UART_SIZE:
            return self._load_uart(addr)
        if MMIO_CYCLE_CNT_BASE <= addr < MMIO_CYCLE_CNT_BASE + MMIO_CYCLE_CNT_SIZE:
            return self._load_cycle_cnt(addr)
        if MMIO_NPU_BASE <= addr < MMIO_NPU_BASE + MMIO_NPU_SIZE:
            return self._load_npu(addr)
        if MMIO_DISPLAY_BASE <= addr < MMIO_DISPLAY_BASE + MMIO_DISPLAY_SIZE:
            return self.display
        raise ValueError(f"load from unmapped address {addr:#010x}")

    def store(self, addr: int, funct3: int, value: int) -> None:
        addr &= MASK32
        value &= MASK32
        if MAIN_MEM_BASE <= addr < MAIN_MEM_BASE + MAIN_MEM_SIZE:
            self._store_main_mem(addr, funct3, value)
            return
        if MMIO_UART_BASE <= addr < MMIO_UART_BASE + MMIO_UART_SIZE:
            self._store_uart(addr, value)
            return
        if MMIO_CYCLE_CNT_BASE <= addr < MMIO_CYCLE_CNT_BASE + MMIO_CYCLE_CNT_SIZE:
            return  # writes to the counter are ignored (interface_spec.md §8)
        if MMIO_NPU_BASE <= addr < MMIO_NPU_BASE + MMIO_NPU_SIZE:
            self._store_npu(addr, value)
            return
        if MMIO_DISPLAY_BASE <= addr < MMIO_DISPLAY_BASE + MMIO_DISPLAY_SIZE:
            self.display = value & 0xF_FFFF  # the whole store word, [19:0] kept
            self.display_log.append(self.display)
            return
        raise ValueError(f"store to unmapped address {addr:#010x}")

    def _load_main_mem(self, addr: int, funct3: int) -> int:
        off = addr - MAIN_MEM_BASE
        if funct3 == F3_WORD:
            return int.from_bytes(self.memory[off : off + 4], "little")
        if funct3 == F3_BYTE:
            return sign_extend(self.memory[off], 8)
        if funct3 == F3_BYTE_U:
            return self.memory[off]
        if funct3 == F3_HALF:
            return sign_extend(int.from_bytes(self.memory[off : off + 2], "little"), 16)
        if funct3 == F3_HALF_U:
            return int.from_bytes(self.memory[off : off + 2], "little")
        raise ValueError(f"bad load funct3 {funct3:#05b}")

    def _store_main_mem(self, addr: int, funct3: int, value: int) -> None:
        off = addr - MAIN_MEM_BASE
        if funct3 == F3_WORD:
            self.memory[off : off + 4] = value.to_bytes(4, "little")
        elif funct3 == F3_BYTE:
            self.memory[off] = value & 0xFF
        elif funct3 == F3_HALF:
            self.memory[off : off + 2] = (value & 0xFFFF).to_bytes(2, "little")
        else:
            raise ValueError(f"bad store funct3 {funct3:#05b}")

    def _load_uart(self, addr: int) -> int:
        reg = addr - MMIO_UART_BASE
        if reg == 0x0:  # TXDATA: reads 0 (interface_spec.md §8)
            return 0
        if reg == 0x4:  # STATUS: bit0 tx_busy (always 0 here), bit1 rx_ready
            return 0b10 if self.uart_rx_queue else 0
        if reg == 0x8:  # RXDATA: pop the next byte, clearing rx_ready
            return self.uart_rx_queue.pop(0) if self.uart_rx_queue else 0
        return 0  # reserved window, reads 0

    def _store_uart(self, addr: int, value: int) -> None:
        reg = addr - MMIO_UART_BASE
        if reg == 0x0:  # TXDATA
            self.uart_tx_log.append(value & 0xFF)
        # STATUS/RXDATA/reserved: writes ignored

    def _load_cycle_cnt(self, addr: int) -> int:
        reg = addr - MMIO_CYCLE_CNT_BASE
        if reg == 0x0:
            return self.cycle_count & MASK32
        if reg == 0x4:
            return (self.cycle_count >> 32) & MASK32
        return 0

    # -- NPU (interface_spec.md §8, "NPU registers") --------------------

    def _load_npu(self, addr: int) -> int:
        reg = addr - MMIO_NPU_BASE
        if reg == NPU_CTRL:
            return 0  # "Reads return zero."
        if reg == NPU_STATUS:
            return (
                (NPU_STATUS_DONE if self.npu_done else 0)
                | (NPU_STATUS_BUSY if self.npu_busy else 0)
                | (NPU_STATUS_ERROR if self.npu_error else 0)
            )
        if reg == NPU_SRC_A_ADDR:
            return self.npu_src_a_addr
        if reg == NPU_SRC_B_ADDR:
            return self.npu_src_b_addr
        if reg == NPU_DST_ADDR:
            return self.npu_dst_addr
        if reg == NPU_DIM_M:
            return self.npu_dim_m
        if reg == NPU_DIM_K:
            return self.npu_dim_k
        if reg == NPU_DIM_N:
            return self.npu_dim_n
        return 0  # reserved, reads 0

    def _store_npu(self, addr: int, value: int) -> None:
        reg = addr - MMIO_NPU_BASE
        if reg == NPU_STATUS:
            return  # "Writes have no effect."
        if self.npu_busy:
            return  # "While BUSY, ignore START and configuration writes."
        if reg == NPU_CTRL:
            if value & 0x1:
                self._npu_start()
            return
        if reg == NPU_SRC_A_ADDR:
            self.npu_src_a_addr = value
        elif reg == NPU_SRC_B_ADDR:
            self.npu_src_b_addr = value
        elif reg == NPU_DST_ADDR:
            self.npu_dst_addr = value
        elif reg == NPU_DIM_M:
            self.npu_dim_m = value
        elif reg == NPU_DIM_K:
            self.npu_dim_k = value
        elif reg == NPU_DIM_N:
            self.npu_dim_n = value
        # reserved offsets: writes have no effect

    def _npu_start(self) -> None:
        """Validate the latched configuration and, if valid, run the matmul
        to completion synchronously (see the module docstring's note on
        why this isn't modeled as busy-for-N-cycles)."""
        self.npu_done = False
        self.npu_error = False

        m, k, n = self.npu_dim_m, self.npu_dim_k, self.npu_dim_n
        a_addr, b_addr, c_addr = self.npu_src_a_addr, self.npu_src_b_addr, self.npu_dst_addr

        def in_range(start: int, size: int) -> bool:
            # "exact arithmetic without address or size wraparound"
            return 0 <= start and start + size <= MAIN_MEM_SIZE

        valid = (
            m > 0
            and k > 0
            and n > 0
            and c_addr % 4 == 0
            and in_range(a_addr, m * k)
            and in_range(b_addr, k * n)
            and in_range(c_addr, 4 * m * n)
        )
        if valid:
            c_end = c_addr + 4 * m * n
            a_end = a_addr + m * k
            b_end = b_addr + k * n
            disjoint_from_a = c_end <= a_addr or a_end <= c_addr
            disjoint_from_b = c_end <= b_addr or b_end <= c_addr
            valid = disjoint_from_a and disjoint_from_b

        if not valid:
            self.npu_error = True
            self.npu_busy = False
            return

        self.npu_busy = True  # observable only in principle -- see the
        # module docstring; this synchronous model never yields control
        # between here and clearing it below, so nothing can poll it.
        for i in range(m):
            for j in range(n):
                acc = 0
                for kk in range(k):
                    a_val = to_signed8(self.memory[a_addr + i * k + kk])
                    b_val = to_signed8(self.memory[b_addr + kk * n + j])
                    acc += a_val * b_val
                dst = c_addr + 4 * (i * n + j)
                self.memory[dst : dst + 4] = (acc & MASK32).to_bytes(4, "little")

        self.npu_busy = False
        self.npu_done = True


# ---------------------------------------------------------------------------
# Execute
# ---------------------------------------------------------------------------


def _alu_op_reg(funct3: int, funct7: int, a: int, b: int) -> tuple[int, bool]:
    """OPCODE_OP's funct7/funct3 table (rtl/control.sv). Returns (result, legal)."""
    shamt = b & 0x1F
    if funct3 == 0b000:
        return ((a + b) & MASK32 if funct7 == F7_BASE else (a - b) & MASK32), True
    if funct3 == 0b001 and funct7 == F7_BASE:
        return (a << shamt) & MASK32, True
    if funct3 == 0b010 and funct7 == F7_BASE:
        return (1 if to_signed32(a) < to_signed32(b) else 0), True
    if funct3 == 0b011 and funct7 == F7_BASE:
        return (1 if a < b else 0), True
    if funct3 == 0b100 and funct7 == F7_BASE:
        return a ^ b, True
    if funct3 == 0b101:
        if funct7 == F7_BASE:
            return a >> shamt, True
        if funct7 == F7_ALT:
            return (to_signed32(a) >> shamt) & MASK32, True
        return 0, False
    if funct3 == 0b110 and funct7 == F7_BASE:
        return a | b, True
    if funct3 == 0b111 and funct7 == F7_BASE:
        return a & b, True
    return 0, False


def _alu_op_imm(funct3: int, funct7: int, a: int, b: int) -> tuple[int, bool]:
    """OPCODE_OP_IMM's funct3 table (rtl/control.sv)."""
    shamt = b & 0x1F
    if funct3 == 0b000:
        return (a + b) & MASK32, True
    if funct3 == 0b010:
        return (1 if to_signed32(a) < to_signed32(b) else 0), True
    if funct3 == 0b011:
        return (1 if a < b else 0), True
    if funct3 == 0b100:
        return a ^ b, True
    if funct3 == 0b110:
        return a | b, True
    if funct3 == 0b111:
        return a & b, True
    if funct3 == 0b001:
        return (a << shamt) & MASK32, funct7 == F7_BASE
    if funct3 == 0b101:
        if funct7 == F7_BASE:
            return a >> shamt, True
        if funct7 == F7_ALT:
            return (to_signed32(a) >> shamt) & MASK32, True
        return 0, False
    return 0, False


def _branch_taken(funct3: int, a: int, b: int) -> bool:
    if funct3 == F3_BEQ:
        return a == b
    if funct3 == F3_BNE:
        return a != b
    if funct3 == F3_BLT:
        return to_signed32(a) < to_signed32(b)
    if funct3 == F3_BGE:
        return to_signed32(a) >= to_signed32(b)
    if funct3 == F3_BLTU:
        return a < b
    if funct3 == F3_BGEU:
        return a >= b
    return False


def step(state: CpuState) -> tuple[int, int, int] | None:
    """Execute exactly one instruction at state.pc, mutating state in place.

    Returns a (pc, rd, value) trace entry if this instruction committed a
    register write (matching rtl/regfile.sv: x0 writes never happen, so
    rd == 0 never produces an entry), else None.
    """
    pc = state.pc
    instr = int.from_bytes(state.memory[pc : pc + 4], "little")
    d = decode(instr)
    trace_entry: tuple[int, int, int] | None = None
    next_pc = (pc + 4) & MASK32

    if d.opcode == OPCODE_OP:
        a, b = state.read_reg(d.rs1), state.read_reg(d.rs2)
        result, legal = _alu_op_reg(d.funct3, d.funct7, a, b)
        if legal:
            value = state.write_reg(d.rd, result)
            if d.rd != 0:
                trace_entry = (pc, d.rd, value)

    elif d.opcode == OPCODE_OP_IMM:
        a, b = state.read_reg(d.rs1), imm_i(instr)
        result, legal = _alu_op_imm(d.funct3, d.funct7, a, b)
        if legal:
            value = state.write_reg(d.rd, result)
            if d.rd != 0:
                trace_entry = (pc, d.rd, value)

    elif d.opcode == OPCODE_LOAD:
        if d.funct3 in (F3_BYTE, F3_HALF, F3_WORD, F3_BYTE_U, F3_HALF_U):
            addr = (state.read_reg(d.rs1) + imm_i(instr)) & MASK32
            value = state.write_reg(d.rd, state.load(addr, d.funct3))
            if d.rd != 0:
                trace_entry = (pc, d.rd, value)

    elif d.opcode == OPCODE_STORE:
        if d.funct3 in (F3_BYTE, F3_HALF, F3_WORD):
            addr = (state.read_reg(d.rs1) + imm_s(instr)) & MASK32
            state.store(addr, d.funct3, state.read_reg(d.rs2))

    elif d.opcode == OPCODE_BRANCH:
        if d.funct3 in (F3_BEQ, F3_BNE, F3_BLT, F3_BGE, F3_BLTU, F3_BGEU):
            a, b = state.read_reg(d.rs1), state.read_reg(d.rs2)
            if _branch_taken(d.funct3, a, b):
                next_pc = (pc + imm_b(instr)) & MASK32

    elif d.opcode == OPCODE_JAL:
        value = state.write_reg(d.rd, (pc + 4) & MASK32)
        if d.rd != 0:
            trace_entry = (pc, d.rd, value)
        next_pc = (pc + imm_j(instr)) & MASK32

    elif d.opcode == OPCODE_JALR:
        if d.funct3 == 0b000:
            target = (state.read_reg(d.rs1) + imm_i(instr)) & MASK32 & ~1
            value = state.write_reg(d.rd, (pc + 4) & MASK32)
            if d.rd != 0:
                trace_entry = (pc, d.rd, value)
            next_pc = target & MASK32

    elif d.opcode == OPCODE_LUI:
        value = state.write_reg(d.rd, imm_u(instr))
        if d.rd != 0:
            trace_entry = (pc, d.rd, value)

    elif d.opcode == OPCODE_AUIPC:
        value = state.write_reg(d.rd, (pc + imm_u(instr)) & MASK32)
        if d.rd != 0:
            trace_entry = (pc, d.rd, value)

    # Any other opcode (including one control.sv's table doesn't
    # recognize): silent NOP, pc+4 only — matches control.sv's `legal`
    # default driving every side-effect output low.

    state.pc = next_pc
    state.cycle_count += 1
    return trace_entry


def run(program: bytes, max_steps: int = 10_000) -> list[tuple[int, int, int]]:
    """Run `program` starting at pc=0; return a (pc, rd, value) trace of
    register writes. Stops at max_steps, or earlier if execution lands on
    an unconditional self-jump (the `_hang: j _hang` loop every
    software/startup.s program ends in)."""
    state = CpuState()
    state.memory[: len(program)] = program
    trace: list[tuple[int, int, int]] = []

    for _ in range(max_steps):
        pc_before = state.pc
        entry = step(state)
        if entry is not None:
            trace.append(entry)
        if state.pc == pc_before:
            break  # spinning on an unconditional jump to itself

    return trace


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <program.bin>", file=sys.stderr)
        sys.exit(1)

    with open(sys.argv[1], "rb") as f:
        image = f.read()

    for pc, rd, value in run(image):
        print(f"{pc:#010x}: x{rd} <= {value:#010x}")
