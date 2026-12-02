"""CPU/NPU shared-memory arbitration, contended case (NAN-69, PRD FR-12).

The real core runs software/programs/bus_stress.S (dense back-to-back loads
and stores) while the real NPU runs a 9x5x11 int8 matmul (partial tiles) in
the same memory. The rule under test (interface_spec.md §12): the CPU always
wins the data port; the NPU waits.

Checked:
  1. Contention really happened: the NPU was refused (valid && !ready) while
     the CPU was running, and was also granted turns in between.
  2. The CPU was never slowed or disturbed: same cycle count as a run with
     the NPU idle, and its register trace equals pyref.py's exactly.
  3. The NPU's result is bit-exact: memory C equals pyref's NPU model run on
     the same operands (NFR-04), and nothing outside C changed.
"""

import random
import sys
from pathlib import Path

import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer

from harness import REPO, check_against_pyref, mem_word, run_program

sys.path.insert(0, str(REPO / "software" / "model"))
import pyref  # noqa: E402

BIN = REPO / "software" / "programs" / "build" / "bus_stress.bin"
A, B, C = 0x8000, 0x8400, 0x9000
M_, K_, N_ = 9, 5, 11
RESULT = 0x5FF0

baseline_cycles = {}


def operands():
    rng = random.Random(0x69)
    a = bytes(rng.randrange(256) for _ in range(M_ * K_))
    b = bytes(rng.randrange(256) for _ in range(K_ * N_))
    return a, b


def poke_bytes(core, addr, data):
    """Write bytes into data_mem through its array (only during reset)."""
    padded = bytes(addr % 4) + data
    padded += bytes(-len(padded) % 4)
    base = addr - addr % 4
    for i in range(0, len(padded), 4):
        core.u_mem.mem[(base + i) // 4].value = int.from_bytes(padded[i:i + 4], "little")


async def write_npu_reg(dut, offset, value):
    await FallingEdge(dut.clk)
    dut.npu_reg_offset.value = offset
    dut.npu_reg_wdata.value = value
    dut.npu_reg_write.value = 1
    await RisingEdge(dut.clk)
    await Timer(1, unit="ns")
    dut.npu_reg_write.value = 0


def idle_npu_inputs(dut):
    dut.npu_reg_offset.value = pyref.NPU_STATUS
    dut.npu_reg_write.value = 0
    dut.npu_reg_wdata.value = 0


@cocotb.test()
async def test_baseline_cpu_alone(dut):
    """bus_stress with the NPU idle: the reference cycle count."""
    idle_npu_inputs(dut)
    run = await run_program(dut, core=dut.u_core)
    check_against_pyref(dut, run, BIN)
    baseline_cycles["cpu"] = run.cycles
    dut._log.info("baseline: bus_stress takes %d cycles with the NPU idle", run.cycles)


@cocotb.test()
async def test_contended_cpu_and_npu(dut):
    """CPU hammering memory while the NPU runs: CPU unaffected, NPU waits, both correct."""
    core, npu = dut.u_core, dut.u_npu
    idle_npu_inputs(dut)
    a, b = operands()
    stats = {"stall": 0, "grant": 0, "stall_cpu_running": 0, "grant_cpu_running": 0}
    cpu_running = {"on": True}

    async def load_operands_and_start_npu():
        await RisingEdge(dut.clk)                    # in reset, after time-0 init
        poke_bytes(core, A, a)
        poke_bytes(core, B, b)
        await RisingEdge(dut.rst_n)
        for offset, value in zip(range(0x08, 0x20, 4), (A, B, C, M_, K_, N_)):
            await write_npu_reg(dut, offset, value)
        await write_npu_reg(dut, pyref.NPU_CTRL, 1)
        dut.npu_reg_offset.value = pyref.NPU_STATUS

    async def watch_port():
        while True:
            await FallingEdge(dut.clk)
            await Timer(1, unit="ns")
            if not int(npu.mem_valid.value):
                continue
            ready = int(core.npu_mem_ready.value)
            key = "grant" if ready else "stall"
            stats[key] += 1
            if cpu_running["on"]:
                stats[key + "_cpu_running"] += 1
            if ready:
                assert not int(core.u_arb.cpu_access.value), "NPU granted during a CPU access"

    cocotb.start_soon(load_operands_and_start_npu())
    cocotb.start_soon(watch_port())
    run = await run_program(dut, core=core)
    cpu_running["on"] = False

    # Let the NPU finish uncontended now that the CPU is parked.
    for _ in range(20000):
        await FallingEdge(dut.clk)
        if int(dut.npu_reg_rdata.value) & pyref.NPU_STATUS_DONE:
            break
    else:
        raise AssertionError("NPU never reported DONE")
    assert int(dut.npu_reg_rdata.value) == pyref.NPU_STATUS_DONE

    # 1. Real contention, in both directions.
    assert stats["stall_cpu_running"] > 0, f"no contention happened: {stats}"
    assert stats["grant_cpu_running"] > 0, f"NPU never got a turn while the CPU ran: {stats}"

    # 2. The CPU didn't notice: same cycles as alone, exact pyref trace + result.
    assert run.cycles == baseline_cycles["cpu"], (
        f"CPU took {run.cycles} cycles with the NPU, {baseline_cycles['cpu']} alone")
    state = check_against_pyref(dut, run, BIN)
    for addr in (RESULT, RESULT + 4):
        want = int.from_bytes(state.memory[addr:addr + 4], "little")
        assert mem_word(core, addr) == want, f"CPU result at {addr:#x}"

    # 3. The NPU's result is bit-exact against pyref's NPU model.
    ref = pyref.CpuState()
    ref.memory[A:A + len(a)] = a
    ref.memory[B:B + len(b)] = b
    for offset, value in zip(range(0x08, 0x20, 4), (A, B, C, M_, K_, N_)):
        ref.store(pyref.MMIO_NPU_BASE + offset, 2, value)
    ref.store(pyref.MMIO_NPU_BASE + pyref.NPU_CTRL, 2, 1)
    for i in range(M_ * N_):
        addr = C + 4 * i
        want = int.from_bytes(ref.memory[addr:addr + 4], "little")
        assert mem_word(core, addr) == want, f"C[{i // N_}][{i % N_}] @ {addr:#x}"
    assert mem_word(core, C + 4 * M_ * N_) == 0, "NPU wrote past the end of C"

    dut._log.info("contended: NPU refused %d times and granted %d times while the CPU ran "
                  "(%d/%d in total); CPU cycles unchanged at %d; CPU trace and NPU result exact",
                  stats["stall_cpu_running"], stats["grant_cpu_running"],
                  stats["stall"], stats["grant"], run.cycles)
