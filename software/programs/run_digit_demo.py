"""NAN-79: build the end-to-end digit-classifier demo image and the
pyref.py-computed expected UART text, for a real held-out MNIST test
image -- docs/prd.md FR-20, the Full tier's "done" condition.

`prepare` runs the same compiler -> llc -> as/ld -> objcopy pipeline
NAN-74/76/78 already use (mode=cpu_npu, so the model's matmuls run on
NAN-66's simulated NPU register model here and the real NPU once this
image is loaded onto the board), picks one MNIST test-set image this
model's quantized reference already classifies correctly (so the demo
shows a correct answer, not a lucky guess), and writes:
  - build/nan79_demo.hex          -- the $readmemh image fpga_top's block
                                      RAM loads, for the real FPGA build
                                      (fpga/build.sh) or the tb/fpga_top
                                      cocotb simulation (PROGRAM=nan79_demo)
  - build/nan79_demo.expected.txt -- the exact ASCII bytes nan79_demo.S
                                      must print over UART ("DIGIT=<n>\\n"),
                                      computed by running the same image
                                      through pyref.py

`check` takes a raw UART capture from the real board (or the cocotb sim)
and confirms it matches that expected text byte-for-byte -- this is the
one step this script cannot do itself: it needs either a Basys 3 wired up
over USB-serial and Vivado to program it, or a working RTL simulator for
tb/fpga_top (see that directory's Makefile)."""

import argparse
import subprocess
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
BUILD = REPO / "software" / "programs" / "build"
EXPORT = REPO / "compiler" / "quantize" / "export"
sys.path[:0] = [
    str(REPO / "compiler" / "frontend"),
    str(REPO / "compiler" / "codegen"),
    str(REPO / "compiler" / "quantize"),
    str(REPO / "software" / "model"),
]


def _quantize_image(image_flat: np.ndarray, input_scale: float) -> np.ndarray:
    return np.clip(np.round(image_flat / input_scale), -127, 127).astype(np.int8)


def _pick_held_out_image(module):
    """The first MNIST test-set image (checked in a fixed, small index
    range so the demo is reproducible) whose quantized reference
    prediction matches its true label."""
    import quantize as q
    from train import get_mnist_datasets

    _, test_set = get_mnist_datasets()
    input_scale = module.tensors["input"].scale
    w1 = module.tensors["fc1_weight_int8.bin"]
    b1 = module.tensors["fc1_bias_int32.bin"]
    w2 = module.tensors["fc2_weight_int8.bin"]
    b2 = module.tensors["fc2_bias_int32.bin"]
    hidden_scale = module.tensors["hidden"].scale

    for idx in range(20):
        img, label = test_set[idx]
        x = img.view(-1).numpy()
        logits = q.quantized_forward(
            x[None, :], w1.data, b1.data, b1.scale, w2.data, b2.data, b2.scale,
            input_scale, hidden_scale,
        )
        predicted = int(logits.argmax())
        if predicted == int(label):
            return idx, _quantize_image(x, input_scale), predicted
    raise ValueError("no image in test_set[:20] had a correct quantized prediction")


def run_reference(image: bytes) -> str:
    import pyref

    state = pyref.CpuState()
    if len(image) > len(state.memory):
        raise ValueError("program image exceeds shared RAM")
    state.memory[: len(image)] = image
    for _ in range(2_000_000):
        pc = state.pc
        pyref.step(state)
        if state.pc == pc:
            break
    else:
        raise ValueError("pyref did not reach the halt loop")
    return bytes(state.uart_tx_log).decode("ascii")


def prepare(args):
    from codegen import MODE_CPU_NPU, emit_llvm_ir
    from frontend import parse

    module = parse(EXPORT)
    idx, x_q, predicted = _pick_held_out_image(module)

    BUILD.mkdir(parents=True, exist_ok=True)
    ir = BUILD / "nan79_demo.ll"
    asm = BUILD / "nan79_demo_infer.s"
    stimulus = BUILD / "nan79_demo_input.s"
    elf = BUILD / "nan79_demo.elf"
    binary = BUILD / "nan79_demo.bin"
    hex_image = BUILD / "nan79_demo.hex"
    expected_path = BUILD / "nan79_demo.expected.txt"

    ir.write_text(emit_llvm_ir(module, mode=MODE_CPU_NPU), encoding="ascii")
    stimulus.write_text(
        ".section .rodata\n.globl test_image\ntest_image:\n"
        + "".join(
            ".byte " + ",".join(str(int(v)) for v in x_q[i : i + 16]) + "\n"
            for i in range(0, len(x_q), 16)
        ),
        encoding="ascii",
    )
    subprocess.run([args.llc, "-mtriple=riscv32", str(ir), "-o", str(asm)], check=True)
    software = REPO / "software"
    subprocess.run(
        [
            args.cross + "gcc", "-march=rv32i", "-mabi=ilp32", "-mno-relax",
            "-nostdlib", "-T", str(software / "linker.ld"),
            str(software / "startup.s"), str(asm), str(stimulus),
            str(software / "programs" / "nan79_demo.S"), "-lgcc", "-o", str(elf),
        ],
        check=True,
    )
    objcopy = args.cross + "objcopy"
    subprocess.run([objcopy, "-O", "binary", str(elf), str(binary)], check=True)

    expected_text = run_reference(binary.read_bytes())
    if expected_text != f"DIGIT={predicted}\n":
        raise ValueError(
            f"pyref printed {expected_text!r}, expected 'DIGIT={predicted}\\n'"
        )
    subprocess.run(
        [objcopy, "-O", "verilog", "--verilog-data-width", "4", str(elf), str(hex_image)],
        check=True,
    )
    expected_path.write_text(expected_text, encoding="ascii")
    print(f"test image: MNIST test-set index {idx}, true label and prediction both {predicted}")
    print(f"pyref printed: {expected_text!r}")
    print(f"FPGA image: {hex_image}\nExpected UART capture: {expected_path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("prepare")
    build.add_argument("--llc", default="llc")
    build.add_argument("--cross", default="riscv64-unknown-elf-")
    check = commands.add_parser("check")
    check.add_argument("capture", type=Path, help="raw bytes captured off the board's UART")
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            prepare(args)
        else:
            actual = args.capture.read_bytes()
            expected = (BUILD / "nan79_demo.expected.txt").read_bytes()
            if actual != expected:
                raise ValueError(f"UART mismatch: expected {expected!r}, received {actual!r}")
            print(f"UART matches pyref byte-for-byte: {actual!r}")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
