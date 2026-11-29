"""Exercise the Basys 3 echo through its serial pins at terminal baud."""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, Timer, with_timeout

TERMINAL_BIT_NS = 8681  # 115200 baud rounded to a whole nanosecond
FPGA_BIT_NS = 8640  # 16 * 54 cycles at 100 MHz


async def send_byte(pin, value):
    for bit in [0, *((value >> i) & 1 for i in range(8)), 1]:
        pin.value = bit
        await Timer(TERMINAL_BIT_NS, units="ns")


async def receive_byte(pin):
    await with_timeout(FallingEdge(pin), 1, "ms")
    await Timer(FPGA_BIT_NS // 2, units="ns")
    assert int(pin.value) == 0
    value = 0
    for i in range(8):
        await Timer(FPGA_BIT_NS, units="ns")
        value |= int(pin.value) << i
    await Timer(FPGA_BIT_NS, units="ns")
    assert int(pin.value) == 1
    return value


@cocotb.test()
async def test_back_to_back_uart_echo(dut):
    dut.uart_rx_pin.value = 1
    dut.rst_btn.value = 1
    cocotb.start_soon(Clock(dut.clk_ext, 10, units="ns").start())
    await Timer(100, units="ns")
    assert int(dut.led.value) == 0
    assert int(dut.uart_tx_pin.value) == 1
    dut.rst_btn.value = 0
    await Timer(100, units="ns")

    async def collect_echoes():
        return [await receive_byte(dut.uart_tx_pin) for _ in payload]

    payload = [0xA5, 0x00, 0xFF]
    echoes = cocotb.start_soon(collect_echoes())
    for value in payload:
        await send_byte(dut.uart_rx_pin, value)
    assert await echoes == payload
