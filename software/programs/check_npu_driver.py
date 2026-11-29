"""Validate the NAN-68 driver's raw UART output against NumPy."""
import argparse
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "model"))
import pyref


def check_uart(payload):
    if not payload:
        raise ValueError("No UART output")
    if payload[0] != 0:
        errors = {1: "NPU rejected the request", 2: "NPU timed out"}
        raise ValueError(errors.get(payload[0], f"Unknown status byte {payload[0]}"))
    a = np.array([[-128, 7, 3], [127, -3, 5]], dtype=np.int32)
    b = np.array([[2, -4], [-8, 6], [7, -9]], dtype=np.int32)
    expected = (a @ b).astype("<i4")
    if payload[1:] != expected.tobytes():
        raise ValueError(f"Wrong result bytes: got {payload[1:].hex()}, expected {expected.tobytes().hex()}")
    return expected


def run_model(program):
    cpu = pyref.CpuState()
    cpu.memory[:len(program)] = program
    for _ in range(100_000):
        pc = cpu.pc
        pyref.step(cpu)
        if cpu.pc == pc:
            return bytes(cpu.uart_tx_log)
    raise ValueError("Driver did not reach its halt loop")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--image", type=Path, help="flat driver binary to run in pyref")
    source.add_argument("--uart", type=Path, help="raw UART capture to validate")
    args = parser.parse_args()
    payload = run_model(args.image.read_bytes()) if args.image else args.uart.read_bytes()
    print(check_uart(payload))


if __name__ == "__main__":
    main()
