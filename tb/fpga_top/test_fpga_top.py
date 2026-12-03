"""The whole Basys 3 design in simulation (NAN-60) — see interface_spec.md §9.

fpga_top with the real 100 MHz oscillator, the reset button, and the
GCC-compiled hello.c baked into block RAM through the elf2mem.sh image,
exactly as the bitstream is built. A Python 8N1 receiver watches
uart_tx_pin at 115200 baud, as a laptop terminal would, and the printed text
must equal what hello.c computes (same expectation tb/core checks, and
tb/core also matches it bit-exactly against pyref.py).
"""

import os

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer, with_timeout
from cocotb.utils import get_sim_time

from test_core import hello_expected

TERMINAL_BIT_NS = 8681          # 115200 baud, as the laptop's USB-UART sees it
PROGRAM = os.environ.get("PROGRAM", "hello")


async def receive_byte(pin):
    await FallingEdge(pin)
    await Timer(TERMINAL_BIT_NS // 2, "ns")
    assert int(pin.value) == 0, "bad start bit"
    value = 0
    for i in range(8):
        await Timer(TERMINAL_BIT_NS, "ns")
        value |= int(pin.value) << i
    await Timer(TERMINAL_BIT_NS, "ns")
    assert int(pin.value) == 1, "bad stop bit"
    return value


async def power_on(dut):
    dut.uart_rx_pin.value = 1
    dut.rst_btn.value = 1                       # holding the reset button
    cocotb.start_soon(Clock(dut.clk_ext, 10, "ns").start())
    await Timer(500, "ns")


@cocotb.test()
async def test_cpu_clock_and_reset(dut):
    """clk_cpu is 100 MHz / 4 with a 50% duty cycle; the core stays in reset
    (led[1] off, UART idle) while the button is held, and runs after release."""
    await power_on(dut)
    assert int(dut.led.value) >> 1 & 1 == 0, "core must be in reset while the button is held"
    assert int(dut.uart_tx_pin.value) == 1

    await RisingEdge(dut.clk_cpu)
    t0 = get_sim_time("ns")
    await FallingEdge(dut.clk_cpu)
    t1 = get_sim_time("ns")
    await RisingEdge(dut.clk_cpu)
    t2 = get_sim_time("ns")
    assert (t1 - t0, t2 - t0) == (20, 40), f"clk_cpu high {t1 - t0} ns, period {t2 - t0} ns"

    dut.rst_btn.value = 0
    for _ in range(4):
        await RisingEdge(dut.clk_cpu)
    assert int(dut.led.value) >> 1 & 1 == 1, "led[1] should show the core running"


@cocotb.test(skip=PROGRAM != "hello")
async def test_board_prints_hello_over_uart(dut):
    """Release reset and read hello.c's output off the TX pin at 115200 baud."""
    expected = hello_expected()
    await power_on(dut)
    dut.rst_btn.value = 0

    async def receive_all():
        return bytes([await receive_byte(dut.uart_tx_pin) for _ in expected])

    got = await with_timeout(cocotb.start_soon(receive_all()), 30, "ms")
    assert got == expected, f"UART output mismatch:\n got: {got!r}\n exp: {expected!r}"
    dut._log.info("board printed %d bytes over UART at 115200 baud, matching hello.c",
                  len(expected))


@cocotb.test(skip=PROGRAM != "npu_driver")
async def test_board_runs_npu_driver(dut):
    """Execute the driver on the real CPU and check serial data against NumPy."""
    from check_npu_driver import check_uart

    await power_on(dut)
    dut.rst_btn.value = 0
    status = await with_timeout(receive_byte(dut.uart_tx_pin), 3, "ms")
    payload = bytearray([status])
    if status == 0:
        for _ in range(16):
            payload.append(await with_timeout(receive_byte(dut.uart_tx_pin), 1, "ms"))
    check_uart(payload)


@cocotb.test(skip=PROGRAM != "nan78")
async def test_board_runs_compiler_offload(dut):
    from validate_compiled_fpga import BUILD, decode_report

    expected = (BUILD / "nan78.expected.bin").read_bytes()
    decode_report(expected)
    await power_on(dut)
    dut.rst_btn.value = 0

    async def capture():
        return bytes([await receive_byte(dut.uart_tx_pin) for _ in expected])

    got = await with_timeout(capture(), 30, "ms")
    assert got == expected, f"UART mismatch: expected {expected.hex()}, received {got.hex()}"


@cocotb.test(skip=PROGRAM != "nan79_demo")
async def test_board_runs_digit_classifier_demo(dut):
    """NAN-79, docs/prd.md FR-20: the compiled digit classifier (CPU+NPU
    offload build) prints the predicted digit for a held-out MNIST test
    image, exactly as run_digit_demo.py's `prepare` already checked against
    pyref.py -- this is the same image, running against the real NPU/CPU
    RTL in fpga_top instead of pyref's software model."""
    from run_digit_demo import BUILD

    expected = (BUILD / "nan79_demo.expected.txt").read_bytes()
    await power_on(dut)
    dut.rst_btn.value = 0

    async def capture():
        return bytes([await receive_byte(dut.uart_tx_pin) for _ in expected])

    got = await with_timeout(capture(), 30, "ms")
    assert got == expected, f"UART mismatch: expected {expected!r}, received {got!r}"


async def send_byte(pin, value):
    """Drive one 8N1 frame onto the board's RX pin, as the laptop would."""
    for level in [0] + [(value >> i) & 1 for i in range(8)] + [1]:
        pin.value = level
        await Timer(TERMINAL_BIT_NS, "ns")


async def receive_line(pin, timeout_ms):
    line = bytearray()
    while not line.endswith(b"\n"):
        line.append(await with_timeout(receive_byte(pin), timeout_ms, "ms"))
    return line.decode("ascii")


# 7-segment cathodes {g..a}, active-low, for digits 0-9 (see tb/seg7).
SEG_DIGITS = [0x40, 0x79, 0x24, 0x30, 0x19, 0x12, 0x02, 0x78, 0x00, 0x10]


@cocotb.test(skip=PROGRAM != "nan80_draw")
async def test_board_recognizes_a_drawing(dut):
    """NAN-80: send a drawing over the RX pin, the way draw_digit.py does;
    the real CPU+NPU RTL must reply with the reference digit (the same one
    build_nan80.py's verify checked bit-exactly on pyref.py), report both
    cycle counts, and light that digit on the 7-segment display."""
    from build_nan80 import BUILD

    frame = (BUILD / "nan80_draw.stimulus.bin").read_bytes()
    want = int((BUILD / "nan80_draw.expected.txt").read_text())
    await power_on(dut)
    dut.uart_rx_pin.value = 1
    dut.rst_btn.value = 0
    assert await receive_line(dut.uart_tx_pin, 5) == "READY\n"
    assert int(dut.an.value) == 0xF, "display should be dark before the first digit"

    for b in frame:
        await send_byte(dut.uart_rx_pin, b)
    reply = await receive_line(dut.uart_tx_pin, 200)
    fields = dict(f.split("=") for f in reply.split())
    assert int(fields["DIGIT"]) == want, f"board replied {reply!r}, reference digit {want}"
    npu, cpu = int(fields["NPU"]), int(fields["CPU"])
    assert 0 < npu < cpu, f"expected CPU+NPU faster: {reply!r}"

    lit = set()
    for _ in range(2 ** 17 + 8):                # one full scan of the display
        await RisingEdge(dut.clk_cpu)
        if int(dut.an.value) != 0xF:
            lit.add((int(dut.an.value), int(dut.seg.value)))
    assert lit == {(0b1110, SEG_DIGITS[want])}, f"display showed {lit}"
    dut._log.info("RTL: digit %d, CPU+NPU %d cycles, CPU-only %d cycles, %.1fx speedup",
                  want, npu, cpu, cpu / npu)
