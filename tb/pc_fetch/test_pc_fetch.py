"""PC/fetch testbench — see docs/interface_spec.md §5.

Uses cocotb.handle.Immediate() for every synchronous input write. Plain
`.value = x` (cocotb's default "Deposit" write) lands one clock edge late
against Icarus Verilog for this module's inputs -- confirmed by comparing
against an equivalent plain-Verilog testbench, where a same-cycle set
(no simulator time elapsed) is applied correctly but is 1 cycle late
through cocotb's default write path. Immediate() avoids that gap.

reset() holds rst_n low for two edges then deasserts it; by the time it
returns, pc already reads RESET_PC (0) -- no extra edge is needed before
relying on that value.
"""

import random

import cocotb
from cocotb.clock import Clock
from cocotb.handle import Immediate
from cocotb.triggers import RisingEdge, Timer

MASK32 = (1 << 32) - 1


async def reset(dut):
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.rst_n.value = Immediate(0)
    dut.branch_taken.value = Immediate(0)
    dut.jump_taken.value = Immediate(0)
    dut.branch_target.value = Immediate(0)
    dut.jump_target.value = Immediate(0)
    await RisingEdge(dut.clk)
    await RisingEdge(dut.clk)
    dut.rst_n.value = Immediate(1)


@cocotb.test()
async def test_reset_holds_reset_pc(dut):
    """While rst_n is low, pc stays at RESET_PC (0) across more than one
    clock edge, not just the first after reset asserts."""
    # This test runs first. Under cocotb 2 + Icarus, writes made at time 0
    # are dropped (rst_n stayed Z and pc X), so let 1 ns pass first.
    await Timer(1, unit="ns")
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.rst_n.value = Immediate(0)
    dut.branch_taken.value = Immediate(0)
    dut.jump_taken.value = Immediate(0)
    dut.branch_target.value = Immediate(0)
    dut.jump_target.value = Immediate(0)
    # Sample after each edge settles (settle(), below): right at RisingEdge,
    # pc still shows the value from before that edge.
    for _ in range(3):
        await RisingEdge(dut.clk)
        await settle()
        assert dut.pc.value.integer == 0


@cocotb.test()
async def test_sequential_increment(dut):
    """With nothing asserted, pc advances by 4 every cycle, and pc_plus4
    always tracks the current pc."""
    await reset(dut)
    assert dut.pc.value.integer == 0

    for expected in (4, 8, 12, 16):
        await RisingEdge(dut.clk)
        assert dut.pc.value.integer == expected, f"got {dut.pc.value.integer}"

    assert dut.pc_plus4.value.integer == (dut.pc.value.integer + 4) & MASK32


@cocotb.test()
async def test_branch_taken_loads_branch_target(dut):
    await reset(dut)
    assert dut.pc.value.integer == 0

    dut.branch_taken.value = Immediate(1)
    dut.branch_target.value = Immediate(0x1000)
    await RisingEdge(dut.clk)
    assert dut.pc.value.integer == 0x1000

    # Next cycle, with nothing asserted, resumes pc+4 from the new pc.
    dut.branch_taken.value = Immediate(0)
    await RisingEdge(dut.clk)
    assert dut.pc.value.integer == 0x1004


@cocotb.test()
async def test_jump_taken_loads_jump_target(dut):
    await reset(dut)
    assert dut.pc.value.integer == 0

    dut.jump_taken.value = Immediate(1)
    dut.jump_target.value = Immediate(0x2000)
    await RisingEdge(dut.clk)
    assert dut.pc.value.integer == 0x2000


@cocotb.test()
async def test_jump_taken_has_priority_over_branch_taken(dut):
    """jump_taken > branch_taken > pc+4 — when both fire, jump wins."""
    await reset(dut)
    assert dut.pc.value.integer == 0

    dut.jump_taken.value = Immediate(1)
    dut.jump_target.value = Immediate(0x3000)
    dut.branch_taken.value = Immediate(1)
    dut.branch_target.value = Immediate(0x4000)
    await RisingEdge(dut.clk)
    assert dut.pc.value.integer == 0x3000, (
        f"jump_taken must win over branch_taken, got {dut.pc.value.integer:#x}"
    )


@cocotb.test()
async def test_reset_mid_sequence(dut):
    """Asserting rst_n low again after the PC has advanced snaps it back
    to RESET_PC, regardless of what else is asserted that cycle."""
    await reset(dut)
    await RisingEdge(dut.clk)
    assert dut.pc.value.integer == 4

    dut.rst_n.value = Immediate(0)
    dut.jump_taken.value = Immediate(1)
    dut.jump_target.value = Immediate(0x9999)
    await RisingEdge(dut.clk)
    assert dut.pc.value.integer == 0, "reset must override jump_taken too"


@cocotb.test()
async def test_random_sequence_against_model(dut):
    """Randomized sequence of plain-increment / branch / jump cycles,
    checked against a plain Python model of the priority mux."""
    await reset(dut)
    model_pc = 0
    assert dut.pc.value.integer == model_pc

    rng = random.Random(0xFE7C4)
    for _ in range(150):
        choice = rng.choice(["none", "branch", "jump", "both"])
        branch_taken = choice in ("branch", "both")
        jump_taken = choice in ("jump", "both")
        branch_target = rng.randint(0, MASK32)
        jump_target = rng.randint(0, MASK32)

        dut.branch_taken.value = Immediate(int(branch_taken))
        dut.branch_target.value = Immediate(branch_target)
        dut.jump_taken.value = Immediate(int(jump_taken))
        dut.jump_target.value = Immediate(jump_target)
        await RisingEdge(dut.clk)

        if jump_taken:
            model_pc = jump_target
        elif branch_taken:
            model_pc = branch_target
        else:
            model_pc = (model_pc + 4) & MASK32

        assert dut.pc.value.integer == model_pc, (
            f"{choice}: got {dut.pc.value.integer:#x}, expected {model_pc:#x}"
        )


# ---------------------------------------------------------------------------
# pc_next (NAN-85): the combinational next-PC that drives the BRAM fetch port
# ---------------------------------------------------------------------------

async def settle():
    await Timer(1, unit="ns")


@cocotb.test()
async def test_pc_next_is_reset_pc_during_reset(dut):
    """While rst_n is low, pc_next = RESET_PC even with a jump asserted, so the
    BRAM latches the reset instruction on every edge of reset."""
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())
    dut.rst_n.value = Immediate(0)
    dut.branch_taken.value = Immediate(1)
    dut.branch_target.value = Immediate(0x4000)
    dut.jump_taken.value = Immediate(1)
    dut.jump_target.value = Immediate(0x8000)
    for _ in range(3):
        await RisingEdge(dut.clk)
        await settle()
        assert int(dut.pc_next.value) == 0, f"pc_next {int(dut.pc_next.value):#x} in reset"


@cocotb.test()
async def test_pc_next_mux_priority(dut):
    """pc_next is combinational: pc+4, branch_target, jump_target, jump wins."""
    await reset(dut)
    await RisingEdge(dut.clk)                       # pc = 4
    await settle()
    pc = int(dut.pc.value)
    assert int(dut.pc_next.value) == pc + 4

    dut.branch_taken.value = Immediate(1)
    dut.branch_target.value = Immediate(0x1230)
    await settle()
    assert int(dut.pc_next.value) == 0x1230

    dut.jump_taken.value = Immediate(1)
    dut.jump_target.value = Immediate(0x4560)
    await settle()
    assert int(dut.pc_next.value) == 0x4560, "jump must win over branch"

    dut.branch_taken.value = Immediate(0)
    dut.jump_taken.value = Immediate(0)
    await settle()
    assert int(dut.pc_next.value) == pc + 4


@cocotb.test()
async def test_pc_next_is_the_value_pc_takes(dut):
    """Randomized: whatever pc_next shows before an edge is exactly pc after it."""
    await reset(dut)
    rng = random.Random(0xBEE5)
    for _ in range(150):
        dut.branch_taken.value = Immediate(rng.randint(0, 1))
        dut.branch_target.value = Immediate(rng.randint(0, MASK32))
        dut.jump_taken.value = Immediate(rng.randint(0, 1))
        dut.jump_target.value = Immediate(rng.randint(0, MASK32))
        await settle()
        predicted = int(dut.pc_next.value)
        await RisingEdge(dut.clk)
        await settle()
        assert int(dut.pc.value) == predicted, (
            f"pc {int(dut.pc.value):#x} != pc_next before the edge {predicted:#x}")
