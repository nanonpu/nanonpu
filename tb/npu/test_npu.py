"""Check the standalone RTL against NAN-66 and guard every memory access."""
import random
import sys
from pathlib import Path

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "software" / "model"))
import pyref


async def reset(dut):
    dut.rst_n.value = 0
    dut.reg_offset.value = 0
    dut.reg_write.value = 0
    dut.reg_wdata.value = 0
    dut.mem_ready.value = 0
    dut.mem_rdata.value = 0
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1


async def write_reg(dut, offset, value):
    await FallingEdge(dut.clk)
    dut.reg_offset.value = offset
    dut.reg_wdata.value = value
    dut.reg_write.value = 1
    await RisingEdge(dut.clk)
    await Timer(1, units="ns")
    dut.reg_write.value = 0


async def configure(dut, config):
    for offset, value in zip(range(8, 32, 4), config):
        await write_reg(dut, offset, value)
    await write_reg(dut, pyref.NPU_CTRL, 1)
    dut.reg_offset.value = pyref.NPU_STATUS
    await Timer(1, units="ns")


async def check_matmul(dut, m, k, n):
    rng = random.Random(67 + m)
    a, b = 0x101, 0x403
    c = pyref.MAIN_MEM_SIZE - 4 * m * n
    memory = bytearray([0xA5] * pyref.MAIN_MEM_SIZE)
    memory[a:a + m * k] = bytes(rng.randrange(256) for _ in range(m * k))
    memory[b:b + k * n] = bytes(rng.randrange(256) for _ in range(k * n))
    ref = pyref.CpuState()
    ref.memory[:] = memory
    config = (a, b, c, m, k, n)
    for offset, value in zip(range(8, 32, 4), config):
        ref.store(pyref.MMIO_NPU_BASE + offset, 2, value)
    ref.store(pyref.MMIO_NPU_BASE + pyref.NPU_CTRL, 2, 1)

    await configure(dut, config)
    assert int(dut.reg_rdata.value) == pyref.NPU_STATUS_BUSY
    # No memory grants yet, so these writes must be ignored while busy.
    await write_reg(dut, pyref.NPU_DST_ADDR, 0)
    await write_reg(dut, pyref.NPU_CTRL, 1)
    dut.reg_offset.value = pyref.NPU_STATUS

    stalled = None
    writes = set()
    for cycle in range(20000):
        await FallingEdge(dut.clk)
        if int(dut.reg_rdata.value) == pyref.NPU_STATUS_DONE:
            break
        assert int(dut.reg_rdata.value) == pyref.NPU_STATUS_BUSY
        valid = int(dut.mem_valid.value)
        ready = cycle % 3 != 0
        dut.mem_ready.value = ready
        if stalled is not None:
            assert valid
        if valid:
            addr = int(dut.mem_addr.value)
            is_write = int(dut.mem_write.value)
            data = int(dut.mem_wdata.value)
            if stalled is not None:
                assert (addr, is_write, data) == stalled
            stalled = None if ready else (addr, is_write, data)
            if is_write:
                assert c <= addr < c + 4 * m * n and addr % 4 == 0
                if ready:
                    assert addr not in writes
                    writes.add(addr)
                    memory[addr:addr + 4] = data.to_bytes(4, "little")
            else:
                assert a <= addr < a + m * k or b <= addr < b + k * n
                dut.mem_rdata.value = memory[addr]
    else:
        raise AssertionError("NPU did not finish")
    dut.mem_ready.value = 0
    assert len(writes) == m * n
    assert memory == ref.memory


@cocotb.test()
async def signed_matmul_and_partial_tiles(dut):
    await reset(dut)
    await check_matmul(dut, 1, 2, 1)
    await check_matmul(dut, 9, 5, 11)


@cocotb.test()
async def rejects_invalid_buffers_without_accessing_memory(dut):
    await reset(dut)
    for config in [
        (0x100, 0x200, 0x300, 0, 1, 1),           # zero dimension
        (0x100, 0x200, 0x100, 1, 1, 1),           # destination overlaps A
        (0x100, 0x200, 0x301, 1, 1, 1),           # unaligned destination
        (0x10000, 0x200, 0x300, 1, 1, 1),         # input outside memory
        (0x100, 0x200, 0xFFFC, 1, 1, 2),          # output ends past memory
        (0x100, 0x200, 0x300, 0x80000001, 1, 1),  # dimension truncation
        (0x100, 0x200, 0xFFFFFFFC, 65535, 1, 65535),
    ]:
        ref = pyref.CpuState()
        original = bytes(ref.memory)
        for offset, value in zip(range(8, 32, 4), config):
            ref.store(pyref.MMIO_NPU_BASE + offset, 2, value)
        ref.store(pyref.MMIO_NPU_BASE + pyref.NPU_CTRL, 2, 1)
        assert ref.load(pyref.MMIO_NPU_BASE + pyref.NPU_STATUS, 2) == pyref.NPU_STATUS_ERROR
        assert ref.memory == original
        await configure(dut, config)
        assert int(dut.reg_rdata.value) == pyref.NPU_STATUS_ERROR
        assert int(dut.mem_valid.value) == 0
    await check_matmul(dut, 1, 2, 1)
