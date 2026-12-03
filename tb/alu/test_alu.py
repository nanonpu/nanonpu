"""ALU testbench — see docs/interface_spec.md §1.

This is a cocotb test. cocotb lets us write testbenches for hardware
(the RTL in rtl/alu.sv) in plain Python instead of SystemVerilog. A
simulator (Verilator, per tb/alu/Makefile) runs the actual hardware
simulation, and cocotb drives its inputs / reads its outputs from Python.
"""

# "random" is Python's standard library module for generating random
# numbers — used below to fuzz-test the ALU with lots of input combinations.
import random

# "cocotb" is the testbench framework itself: it provides the @cocotb.test()
# decorator that marks a function as a test cocotb should run.
import cocotb
# "Timer" is a cocotb trigger: "await Timer(1, units='ns')" pauses this
# test for 1 simulated nanosecond, giving the simulator time to actually
# evaluate the combinational logic after we change an input.
from cocotb.triggers import Timer

# A bitmask for 32 bits: binary 32 ones. "(1 << 32) - 1" means "take the
# number 1, shift it left 32 places (so it's 2^32), then subtract 1" —
# the standard trick for "all 1s in N bits." We AND values with this to
# force them to wrap around the same way a real 32-bit hardware register
# would, since plain Python integers don't have a fixed width.
MASK = (1 << 32) - 1

# These constants mirror the alu_op_e enum in rtl/nanonpu_pkg.sv. cocotb
# talks to the DUT (device under test) using plain integers, so we give
# each RTL enum value its matching integer here (same numbering as
# ALU_ADD = 4'h0, ALU_SUB = 4'h1, ... in the SystemVerilog package).
ALU_ADD = 0
ALU_SUB = 1
ALU_AND = 2
ALU_OR = 3
ALU_XOR = 4
ALU_SLT = 5
ALU_SLTU = 6
ALU_SLL = 7
ALU_SRL = 8
ALU_SRA = 9


def to_signed(x, width=32):
    """Reinterpret an unsigned Python int as a signed two's-complement
    number of the given bit width — the software equivalent of
    SystemVerilog's $signed(), since Python ints don't carry a sign bit
    the way hardware registers do."""
    # Make sure x only has `width` bits to begin with.
    x &= MASK
    # If the top bit (the sign bit) is set, this number represents a
    # negative value in two's complement: subtract 2^width to get the
    # actual negative Python integer. Otherwise it's already correct
    # as a non-negative number.
    return x - (1 << width) if x & (1 << (width - 1)) else x


def expected(op, a, b):
    """The reference model: given an op and two operands, compute what
    the ALU's `result` output SHOULD be. This is the same logic as
    rtl/alu.sv, written independently in Python, so the test doesn't just
    check the RTL against itself."""
    # Force a and b into 32-bit unsigned range first, same as real
    # hardware inputs would be.
    a &= MASK
    b &= MASK
    # Shift amount: RISC-V shifts only look at the low 5 bits of b.
    # "0x1F" is hex for 31 (binary 11111) — ANDing with it keeps only
    # those 5 bits.
    shamt = b & 0x1F

    if op == ALU_ADD:
        # "& MASK" truncates back to 32 bits, modeling hardware wraparound
        # on overflow (e.g. 0xFFFFFFFF + 1 wraps to 0).
        return (a + b) & MASK
    if op == ALU_SUB:
        return (a - b) & MASK
    if op == ALU_AND:
        return a & b
    if op == ALU_OR:
        return a | b
    if op == ALU_XOR:
        return a ^ b
    if op == ALU_SLT:
        # Signed less-than: convert both to signed before comparing.
        return 1 if to_signed(a) < to_signed(b) else 0
    if op == ALU_SLTU:
        # Unsigned less-than: a and b are already unsigned here, compare directly.
        return 1 if a < b else 0
    if op == ALU_SLL:
        # Shift left, then mask back down to 32 bits (bits shifted off the
        # top are discarded, same as hardware).
        return (a << shamt) & MASK
    if op == ALU_SRL:
        # Logical right shift: Python's ">>" on a non-negative int already
        # fills with zeros from the left, which is exactly what we want.
        return a >> shamt
    if op == ALU_SRA:
        # Arithmetic right shift: convert to signed first so Python's ">>"
        # sign-extends (fills with the sign bit) instead of zero-filling,
        # then mask back to an unsigned 32-bit pattern for comparison.
        return (to_signed(a) >> shamt) & MASK
    # Should never happen if every op above this line is handled.
    raise ValueError(op)


async def drive(dut, op, a, b):
    """Set the DUT's inputs and wait for the combinational logic to settle.

    `dut` is cocotb's handle to the simulated alu module; dut.a, dut.b,
    dut.alu_op, dut.result, dut.zero correspond directly to the module's
    port names in rtl/alu.sv.
    """
    # ".value = ..." drives a signal, like forcing a wire to a given value
    # in the simulation.
    dut.alu_op.value = op
    dut.a.value = a & MASK
    dut.b.value = b & MASK
    # The ALU is pure combinational logic (always_comb, no clock), so in
    # real hardware the output would already be stable almost instantly.
    # In simulation we still need to "await" a trigger so the simulator's
    # event queue actually runs and propagates the new inputs to the
    # outputs before we read them. 1 ns is more than enough settling time
    # for simple gate-level logic like this.
    await Timer(1, units="ns")


# A plain list of every op, used below to randomly pick one per iteration.
OPS = [ALU_ADD, ALU_SUB, ALU_AND, ALU_OR, ALU_XOR,
       ALU_SLT, ALU_SLTU, ALU_SLL, ALU_SRL, ALU_SRA]

# Maps each op's integer value back to a readable name, purely so failure
# messages say "SLT" instead of a bare "5".
OP_NAMES = {
    ALU_ADD: "ADD", ALU_SUB: "SUB", ALU_AND: "AND", ALU_OR: "OR",
    ALU_XOR: "XOR", ALU_SLT: "SLT", ALU_SLTU: "SLTU", ALU_SLL: "SLL",
    ALU_SRL: "SRL", ALU_SRA: "SRA",
}


# "@cocotb.test()" marks the function right below it as a test case that
# cocotb's test runner will discover and execute automatically.
@cocotb.test()
async def test_alu_directed(dut):
    """Directed cases per op, including the tricky edges."""
    # Each tuple is (op, a, b) — specific, hand-picked inputs chosen to
    # exercise known tricky corners of each operation (overflow, sign
    # edge cases, shift-amount wraparound), rather than relying on luck
    # from random testing alone.
    cases = [
        (ALU_ADD, 1, 1),
        (ALU_ADD, 0xFFFFFFFF, 1),            # wraps to 0
        (ALU_SUB, 5, 3),
        (ALU_SUB, 0, 1),                      # wraps to 0xFFFFFFFF
        (ALU_AND, 0xFF00FF00, 0x0FF00FF0),
        (ALU_OR, 0xFF00FF00, 0x00FF00FF),
        (ALU_XOR, 0xAAAAAAAA, 0xFFFFFFFF),
        (ALU_SLT, 0xFFFFFFFF, 1),             # -1 < 1 -> 1
        (ALU_SLT, 1, 0xFFFFFFFF),             # 1 < -1 -> 0
        (ALU_SLTU, 0xFFFFFFFF, 1),            # unsigned: huge < 1 -> 0
        (ALU_SLTU, 1, 0xFFFFFFFF),            # unsigned: 1 < huge -> 1
        (ALU_SLL, 1, 31),
        (ALU_SLL, 1, 32 + 1),                 # shamt must wrap to 1 (b[4:0])
        (ALU_SRL, 0x80000000, 31),
        (ALU_SRA, 0x80000000, 31),            # sign-extends to all 1s
        (ALU_SRA, 0x7FFFFFFF, 31),            # positive, shifts to 0
    ]
    # Loop over every case: drive it into the simulated ALU, then compare
    # the simulated result against our Python reference model.
    for op, a, b in cases:
        # Apply the inputs and let the simulator settle (defined above).
        await drive(dut, op, a, b)
        # Compute what the answer should be, independently, in Python.
        exp = expected(op, a, b)
        # Read the DUT's actual output. int(...) converts cocotb's signal
        # value to a plain Python int (cocotb 2 dropped ".integer" on 1-bit
        # signals, so use int() everywhere).
        got = int(dut.result.value)
        # "assert" raises an error (failing the test) if the condition is
        # false. The f-string after the comma is only built and shown
        # when the assertion actually fails, to explain what went wrong.
        assert got == exp, (
            f"{OP_NAMES[op]}(a={a:#x}, b={b:#x}) = {got:#x}, expected {exp:#x}"
        )
        # Also check the `zero` flag matches: it should be 1 exactly when
        # the result is 0, and 0 otherwise.
        assert int(dut.zero.value) == (1 if exp == 0 else 0)


@cocotb.test()
async def test_alu_random(dut):
    """Randomized sweep across every op."""
    # A seeded random generator: using a fixed seed (0xA10) means this
    # test generates the exact same "random" sequence every run, so a
    # failure is reproducible instead of flaky.
    rng = random.Random(0xA10)
    # Run 200 random trials.
    for _ in range(200):
        # Pick a random operation and two random 32-bit operands.
        op = rng.choice(OPS)
        a = rng.randint(0, MASK)
        b = rng.randint(0, MASK)
        # Same check as the directed test above: drive, compute expected,
        # read actual, compare.
        await drive(dut, op, a, b)
        exp = expected(op, a, b)
        got = int(dut.result.value)
        assert got == exp, (
            f"{OP_NAMES[op]}(a={a:#x}, b={b:#x}) = {got:#x}, expected {exp:#x}"
        )
        assert int(dut.zero.value) == (1 if exp == 0 else 0)
