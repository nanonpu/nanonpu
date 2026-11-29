"""MMIO testbench — see docs/interface_spec.md §8.

Runs at the real board numbers (100 MHz clock, 115200 baud, so the §8
divisor is 54 and one UART bit is 16 * 54 = 864 clocks). The UART side is
checked bit-by-bit against a Python 8N1 model that drives / samples the
uart_rx / uart_tx pins directly, independent of the RTL.
"""

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from cocotb.utils import get_sim_time

CLK_NS = 10                       # 100 MHz
DIV = round(100_000_000 / 16 / 115_200)
BIT_NS = 16 * DIV * CLK_NS        # 8640 ns

UART_BASE = 0x1000_0000
UART_TXDATA = UART_BASE + 0x0
UART_STATUS = UART_BASE + 0x4
UART_RXDATA = UART_BASE + 0x8
CYCLE_BASE = 0x1000_1000
CYCLE_LO = CYCLE_BASE + 0x0
CYCLE_HI = CYCLE_BASE + 0x4

TX_BUSY = 1 << 0
RX_READY = 1 << 1


async def reset(dut):
    cocotb.start_soon(Clock(dut.clk, CLK_NS, unit="ns").start())
    dut.addr.value = 0
    dut.write_data.value = 0
    dut.mem_read.value = 0
    dut.mem_write.value = 0
    dut.uart_rx.value = 1
    dut.rst_n.value = 0
    await RisingEdge(dut.clk)
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1


async def bus_write(dut, addr, data):
    """One store cycle: drive on the falling edge, commit on the rising edge."""
    await FallingEdge(dut.clk)
    dut.addr.value = addr
    dut.write_data.value = data
    dut.mem_write.value = 1
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.mem_write.value = 0


async def bus_read(dut, addr):
    """One load cycle: read_data is combinational, side effects land on the rising edge."""
    await FallingEdge(dut.clk)
    dut.addr.value = addr
    dut.mem_read.value = 1
    await Timer(1, unit="ns")
    value = int(dut.read_data.value)
    hit = int(dut.hit.value)
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.mem_read.value = 0
    assert hit == 1, f"read of {addr:#010x} did not hit MMIO"
    return value


async def peek(dut, addr):
    """Look at read_data/hit for an address without asserting mem_read (no side effects)."""
    dut.addr.value = addr
    dut.mem_read.value = 0
    await Timer(1, unit="ns")
    return int(dut.read_data.value), int(dut.hit.value)


async def uart_capture(dut):
    """Sample one 8N1 frame off uart_tx mid-bit. Returns (byte, start_time_ns)."""
    await FallingEdge(dut.uart_tx)
    t0 = get_sim_time("ns")
    await Timer(BIT_NS // 2, unit="ns")
    assert int(dut.uart_tx.value) == 0, "start bit not held low"
    byte = 0
    for i in range(8):
        await Timer(BIT_NS, unit="ns")
        byte |= int(dut.uart_tx.value) << i
    await Timer(BIT_NS, unit="ns")
    assert int(dut.uart_tx.value) == 1, "stop bit not high"
    return byte, t0


async def uart_send(dut, byte, bit_ns=BIT_NS, stop=1):
    """Drive one 8N1 frame onto uart_rx."""
    for level in [0] + [(byte >> i) & 1 for i in range(8)] + [stop]:
        dut.uart_rx.value = level
        await Timer(bit_ns, unit="ns")
    dut.uart_rx.value = 1


async def wait_rx_ready(dut, timeout_bits=3):
    for _ in range(timeout_bits * 16 * DIV):
        if (await bus_read(dut, UART_STATUS)) & RX_READY:
            return
    raise AssertionError("rx_ready never set")


@cocotb.test()
async def test_reset_state(dut):
    """After reset: tx idle high, nothing busy or ready, counter near 0."""
    await reset(dut)
    assert int(dut.uart_tx.value) == 1
    assert await bus_read(dut, UART_STATUS) == 0
    assert await bus_read(dut, CYCLE_HI) == 0
    assert await bus_read(dut, CYCLE_LO) < 10


@cocotb.test()
async def test_address_decode(dut):
    """Only the UART (16 B) and cycle-counter (8 B) windows hit; everything else reads 0, hit=0."""
    await reset(dut)
    hits = [UART_BASE + o for o in (0x0, 0x4, 0x8, 0xC, 0x3)] + [CYCLE_LO, CYCLE_HI, CYCLE_BASE + 7]
    misses = [0x0000_0000, 0x0000_FFFC, 0x0FFF_FFFC, UART_BASE - 1, UART_BASE + 0x10,
              CYCLE_BASE - 4, CYCLE_BASE + 8, 0x2000_0000, 0xFFFF_FFFC]
    for a in hits:
        _, hit = await peek(dut, a)
        assert hit == 1, f"{a:#010x} should hit"
    for a in misses:
        data, hit = await peek(dut, a)
        assert (data, hit) == (0, 0), f"{a:#010x}: got data={data:#x} hit={hit}"
    assert (await peek(dut, UART_BASE + 0xC))[0] == 0  # reserved word reads 0


@cocotb.test()
async def test_writes_outside_txdata_do_not_transmit(dut):
    """Stores to memory, STATUS, RXDATA, reserved or the counter never start a frame."""
    await reset(dut)
    for a in (0x0000_0000, 0x0FFF_FFFC, UART_STATUS, UART_RXDATA, UART_BASE + 0xC,
              CYCLE_LO, CYCLE_HI, UART_BASE + 0x10):
        await bus_write(dut, a, 0x55)
    for _ in range(20):
        await RisingEdge(dut.clk)
        assert int(dut.uart_tx.value) == 1
    assert await bus_read(dut, UART_STATUS) & TX_BUSY == 0


@cocotb.test()
async def test_cycle_counter_exact_increment(dut):
    """CYCLE_LO advances by exactly the number of clock edges between two reads."""
    await reset(dut)
    for n in (1, 7, 100):
        await FallingEdge(dut.clk)
        a, _ = await peek(dut, CYCLE_LO)
        for _ in range(n):
            await FallingEdge(dut.clk)
        b, _ = await peek(dut, CYCLE_LO)
        assert b - a == n, f"{n} edges: delta {b - a}"


@cocotb.test()
async def test_cycle_counter_carries_into_high_word(dut):
    """Low word rolls over into the high word (counter is a real 64-bit count)."""
    await reset(dut)
    await FallingEdge(dut.clk)
    dut.cycle_count.value = 0x0000_0001_FFFF_FFF0
    await RisingEdge(dut.clk)
    assert await bus_read(dut, CYCLE_HI) == 1
    for _ in range(20):
        await RisingEdge(dut.clk)
    assert await bus_read(dut, CYCLE_HI) == 2
    assert await bus_read(dut, CYCLE_LO) < 0x20


@cocotb.test()
async def test_uart_tx_frames_and_bit_period(dut):
    """Bytes written to TXDATA come out as correct 8N1 frames at exactly 864 clocks per bit."""
    await reset(dut)
    # 0x01 → start(0) then bit0=1: the line rises exactly one bit after the start edge.
    async def first_bit_width():
        await FallingEdge(dut.uart_tx)
        t0 = get_sim_time("ns")
        await RisingEdge(dut.uart_tx)
        return get_sim_time("ns") - t0

    width = cocotb.start_soon(first_bit_width())
    await bus_write(dut, UART_TXDATA, 0x01)
    assert await width == BIT_NS, f"bit period {await width} ns"
    while int(dut.u_tx.busy.value):
        await RisingEdge(dut.clk)

    for byte in (0x00, 0xFF, 0x55, 0xA5, ord("H"), ord("i")):
        cap = cocotb.start_soon(uart_capture(dut))
        await bus_write(dut, UART_TXDATA, 0xFFFF_FF00 | byte)  # only [7:0] is sent
        assert await bus_read(dut, UART_STATUS) & TX_BUSY
        got, _ = await cap
        assert got == byte, f"sent {byte:#04x}, line carried {got:#04x}"
        while (await bus_read(dut, UART_STATUS)) & TX_BUSY:
            pass


@cocotb.test()
async def test_uart_tx_write_while_busy_is_dropped(dut):
    """A second TXDATA write during a frame is ignored; software must poll tx_busy."""
    await reset(dut)
    cap = cocotb.start_soon(uart_capture(dut))
    await bus_write(dut, UART_TXDATA, 0x3C)
    await bus_write(dut, UART_TXDATA, 0xC3)
    got, _ = await cap
    assert got == 0x3C
    while (await bus_read(dut, UART_STATUS)) & TX_BUSY:
        pass
    for _ in range(2 * 16 * DIV):           # no second frame follows
        await RisingEdge(dut.clk)
        assert int(dut.uart_tx.value) == 1


@cocotb.test()
async def test_uart_rx_bytes_and_ready_clears_on_read(dut):
    """Received bytes appear in RXDATA, set rx_ready, and reading RXDATA clears it."""
    await reset(dut)
    rng = random.Random(0x0A27)
    for byte in [0x00, 0xFF, 0x5A] + [rng.randrange(256) for _ in range(5)]:
        await uart_send(dut, byte)
        await wait_rx_ready(dut)
        status = await bus_read(dut, UART_STATUS)
        assert status & RX_READY
        # Looking at RXDATA without mem_read must not clear the flag.
        data, _ = await peek(dut, UART_RXDATA)
        assert data == byte
        assert (await bus_read(dut, UART_STATUS)) & RX_READY
        assert await bus_read(dut, UART_RXDATA) == byte
        assert (await bus_read(dut, UART_STATUS)) & RX_READY == 0


@cocotb.test()
async def test_uart_rx_tolerates_baud_mismatch(dut):
    """Mid-bit sampling still decodes a sender running 2.5% fast or slow."""
    await reset(dut)
    for scale in (0.975, 1.025):
        for byte in (0x55, 0xA3):
            await uart_send(dut, byte, bit_ns=int(BIT_NS * scale))
            await wait_rx_ready(dut)
            assert await bus_read(dut, UART_RXDATA) == byte, f"scale {scale}"


@cocotb.test()
async def test_uart_rx_rejects_glitch_and_bad_stop_bit(dut):
    """A low pulse shorter than half a bit, or a frame with stop bit 0, delivers nothing."""
    await reset(dut)
    dut.uart_rx.value = 0
    await Timer(BIT_NS // 4, unit="ns")
    dut.uart_rx.value = 1
    await Timer(3 * BIT_NS, unit="ns")
    assert (await bus_read(dut, UART_STATUS)) & RX_READY == 0

    await uart_send(dut, 0x81, stop=0)
    await Timer(2 * BIT_NS, unit="ns")
    assert (await bus_read(dut, UART_STATUS)) & RX_READY == 0

    await uart_send(dut, 0x42)               # receiver recovered
    await wait_rx_ready(dut)
    assert await bus_read(dut, UART_RXDATA) == 0x42


@cocotb.test()
async def test_uart_loopback_echo(dut):
    """uart_tx wired back to uart_rx: every byte sent through TXDATA comes back in RXDATA."""
    await reset(dut)

    async def wire():
        while True:
            dut.uart_rx.value = dut.uart_tx.value
            await Timer(CLK_NS, unit="ns")

    cocotb.start_soon(wire())
    for byte in b"nanonpu\n":
        # rx_ready rises mid stop bit, while tx is still sending it: poll tx_busy
        # before the next write, exactly as driver software has to.
        while (await bus_read(dut, UART_STATUS)) & TX_BUSY:
            pass
        await bus_write(dut, UART_TXDATA, byte)
        await wait_rx_ready(dut, timeout_bits=12)
        assert await bus_read(dut, UART_RXDATA) == byte
