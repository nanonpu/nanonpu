"""Run the same driver binary with the standalone NPU RTL in the loop."""
import os
from pathlib import Path
import sys

import cocotb
from cocotb.triggers import FallingEdge, RisingEdge, Timer

import test_npu

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "software" / "programs"))
from check_npu_driver import check_uart, pyref


class RtlPeripheralCpu(pyref.CpuState):
    """Execute RV32I in pyref and forward the driver's NPU bus accesses."""

    status = 0
    pending_write = None

    def _load_npu(self, addr):
        assert addr == pyref.MMIO_NPU_BASE + pyref.NPU_STATUS
        return self.status

    def _store_npu(self, addr, value):
        assert self.pending_write is None
        self.pending_write = (addr - pyref.MMIO_NPU_BASE, value)


@cocotb.test()
async def driver_binary_matches_numpy_with_real_npu_rtl(dut):
    await test_npu.reset(dut)
    program = Path(os.environ["NPU_DRIVER_IMAGE"]).read_bytes()
    cpu = RtlPeripheralCpu()
    cpu.memory[:len(program)] = program
    saw_busy = False
    for _ in range(2000):
        await FallingEdge(dut.clk)
        dut.reg_write.value = 0
        dut.reg_offset.value = pyref.NPU_STATUS
        await Timer(1, units="ns")
        cpu.status = int(dut.reg_rdata.value)
        saw_busy |= bool(cpu.status & pyref.NPU_STATUS_BUSY)

        previous_pc = cpu.pc
        pyref.step(cpu)
        if cpu.pending_write is not None:
            offset, data = cpu.pending_write
            dut.reg_offset.value = offset
            dut.reg_wdata.value = data
            dut.reg_write.value = 1
            cpu.pending_write = None

        write = None
        dut.mem_ready.value = 1
        if int(dut.mem_valid.value):
            addr = int(dut.mem_addr.value)
            if int(dut.mem_write.value):
                write = (addr, int(dut.mem_wdata.value))
            else:
                dut.mem_rdata.value = cpu.memory[addr]
        await RisingEdge(dut.clk)
        if write is not None:
            addr, data = write
            cpu.memory[addr:addr + 4] = data.to_bytes(4, "little")
        if cpu.pc == previous_pc:
            assert saw_busy
            check_uart(cpu.uart_tx_log)
            return
    raise AssertionError("Driver did not reach its halt loop")
