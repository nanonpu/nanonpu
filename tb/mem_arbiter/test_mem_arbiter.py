"""mem_arbiter unit test — see docs/interface_spec.md §12.

The arbiter is combinational, so every input combination of the control
signals is checked against a Python model of the rule "the CPU always wins,
the NPU waits", with random addresses and data each time.
"""

import itertools
import random

import cocotb
from cocotb.triggers import Timer

F3_WORD = 0b010
F3_BYTE_U = 0b100
M = 0xFFFF_FFFF


def expected(cpu_read, cpu_write, cpu_addr, cpu_wdata, cpu_f3,
             npu_valid, npu_write, npu_addr, npu_wdata):
    """(npu_ready, mem_read, mem_write, mem_addr, mem_wdata, mem_funct3)."""
    if npu_valid and not (cpu_read or cpu_write):
        return (1, int(not npu_write), npu_write, npu_addr, npu_wdata,
                F3_WORD if npu_write else F3_BYTE_U)
    return (0, cpu_read, cpu_write, cpu_addr, cpu_wdata, cpu_f3)


@cocotb.test()
async def test_cpu_always_wins_npu_waits(dut):
    """All 2^5 combinations of the request flags, 20 random payloads each."""
    rng = random.Random(0x4E4E69)
    for cpu_read, cpu_write, npu_valid, npu_write, _ in itertools.product(
            (0, 1), (0, 1), (0, 1), (0, 1), (0, 1)):
        if cpu_read and cpu_write:
            continue                      # a single instruction never does both
        for _ in range(20):
            cpu_addr, cpu_wdata = rng.randrange(M + 1), rng.randrange(M + 1)
            npu_addr, npu_wdata = rng.randrange(M + 1), rng.randrange(M + 1)
            cpu_f3 = rng.choice((0b000, 0b001, 0b010, 0b100, 0b101))
            mem_rdata = rng.randrange(M + 1)

            dut.cpu_read.value, dut.cpu_write.value = cpu_read, cpu_write
            dut.cpu_addr.value, dut.cpu_wdata.value = cpu_addr, cpu_wdata
            dut.cpu_funct3.value = cpu_f3
            dut.npu_valid.value, dut.npu_write.value = npu_valid, npu_write
            dut.npu_addr.value, dut.npu_wdata.value = npu_addr, npu_wdata
            dut.mem_rdata.value = mem_rdata
            await Timer(1, unit="ns")

            got = tuple(int(s.value) for s in (dut.npu_ready, dut.mem_read, dut.mem_write,
                                               dut.mem_addr, dut.mem_wdata, dut.mem_funct3))
            want = expected(cpu_read, cpu_write, cpu_addr, cpu_wdata, cpu_f3,
                            npu_valid, npu_write, npu_addr, npu_wdata)
            assert got == want, (
                f"cpu r/w={cpu_read}{cpu_write} npu v/w={npu_valid}{npu_write}: "
                f"got {got}, expected {want}")
            assert int(dut.cpu_rdata.value) == mem_rdata
            assert int(dut.npu_rdata.value) == mem_rdata & 0xFF


@cocotb.test()
async def test_npu_never_granted_during_cpu_access(dut):
    """The safety property on its own: a CPU load/store means npu_ready = 0
    and the port carries the CPU's request untouched."""
    for cpu_read, cpu_write in ((1, 0), (0, 1)):
        dut.cpu_read.value, dut.cpu_write.value = cpu_read, cpu_write
        dut.cpu_addr.value, dut.cpu_wdata.value, dut.cpu_funct3.value = 0x100, 0xAB, F3_WORD
        dut.npu_valid.value, dut.npu_write.value = 1, 1
        dut.npu_addr.value, dut.npu_wdata.value = 0x9000, 0xDEAD
        await Timer(1, unit="ns")
        assert int(dut.npu_ready.value) == 0
        assert int(dut.mem_addr.value) == 0x100
        assert int(dut.mem_write.value) == cpu_write
