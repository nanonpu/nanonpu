"""NAN-80: build and verify the draw-a-digit demo / cycle-count benchmark.

    python software/programs/build_nan80.py build  [--llc llc-18] [--cross riscv64-unknown-elf-]
    python software/programs/build_nan80.py verify

`build` compiles the exported classifier twice with compiler/ -- once
CPU+NPU (infer_npu, globals g_npu_*) and once CPU-only (infer_cpu,
globals g_cpu_*) -- generates pixel_lut (byte 0..255 -> the model's int8
input, from its input scale), and links both with nan80_draw.c into
build/nan80_draw.{elf,bin,hex}.

`verify` runs that image on pyref.py with drawings sent over its UART
model, the way draw_digit.py sends them, and checks that every reply's
digit (both builds) and the DISPLAY register match an integer NumPy
reference of the compiled model, bit for bit (prd.md NFR-04). It also
writes build/nan80_draw.stimulus.bin and .expected.txt for tb/fpga_top's
RTL run (PROGRAM=nan80_draw).
"""

import argparse
import subprocess
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
PROGRAMS = REPO / "software" / "programs"
BUILD = PROGRAMS / "build"
EXPORT = REPO / "compiler" / "quantize" / "export"
sys.path[:0] = [str(REPO / "compiler" / "frontend"), str(REPO / "compiler" / "codegen"),
                str(REPO / "software" / "model"), str(PROGRAMS)]

from codegen import (FIXED_POINT_SHIFT_BITS, MODE_CPU_NPU, MODE_CPU_ONLY,  # noqa: E402
                     compute_fixed_point_multiplier, emit_llvm_ir)
from frontend import parse  # noqa: E402

INT8_MAX = 127


def pixel_lut(input_scale):
    """Byte p -> int8 model input: the same float32 math as quantize.py's
    quantized_forward on a ToTensor image (p / 255, scaled, rounded, clipped)."""
    x = np.arange(256, dtype=np.float32) / np.float32(255.0)
    return np.clip(np.round(x / input_scale), -INT8_MAX, INT8_MAX).astype(np.int8)


def reference_digit(module, pixels):
    """Integer reference of the compiled model, op for op as codegen.py emits
    it: fc1 matmul + bias, ReLU, fixed-point requantize ((acc * M) >> 16,
    clamped to +-127), fc2 matmul + bias, argmax (first maximum wins)."""
    t = module.tensors
    x = pixel_lut(t["input"].scale)[np.asarray(pixels, dtype=np.uint8)].astype(np.int64)
    acc1 = x @ t["fc1_weight_int8.bin"].data.astype(np.int64) + t["fc1_bias_int32.bin"].data
    acc1 = np.maximum(acc1, 0)
    m = compute_fixed_point_multiplier(t["fc1_bias_int32.bin"].scale / t["hidden"].scale)
    hidden = np.clip((acc1 * m) >> FIXED_POINT_SHIFT_BITS, -INT8_MAX, INT8_MAX)
    acc2 = hidden @ t["fc2_weight_int8.bin"].data.astype(np.int64) + t["fc2_bias_int32.bin"].data
    return int(np.argmax(acc2))


def build(args):
    module = parse(EXPORT)
    BUILD.mkdir(parents=True, exist_ok=True)
    objs = []
    for tag, mode in (("npu", MODE_CPU_NPU), ("cpu", MODE_CPU_ONLY)):
        ir = emit_llvm_ir(module, function_name=f"infer_{tag}", mode=mode)
        ll = BUILD / f"nan80_infer_{tag}.ll"
        asm = BUILD / f"nan80_infer_{tag}.s"
        ll.write_text(ir.replace("@g_", f"@g_{tag}_"), encoding="ascii")
        subprocess.run([args.llc, "-mtriple=riscv32", "-mattr=-c", str(ll), "-o", str(asm)], check=True)
        objs.append(str(asm))

    lut = BUILD / "nan80_pixel_lut.s"
    values = pixel_lut(module.tensors["input"].scale)
    lut.write_text(".section .rodata\n.globl pixel_lut\npixel_lut:\n" + "".join(
        ".byte " + ",".join(str(int(v)) for v in values[i:i + 16]) + "\n"
        for i in range(0, 256, 16)), encoding="ascii")

    elf = BUILD / "nan80_draw.elf"
    software = REPO / "software"
    subprocess.run([args.cross + "gcc", "-march=rv32i", "-mabi=ilp32", "-O2", "-mno-relax",
                    "-ffreestanding", "-fno-builtin", "-Wall", "-Wextra", "-nostdlib",
                    "-T", str(software / "linker.ld"), "-Wl,--no-warn-rwx-segments",
                    str(software / "startup.s"), str(PROGRAMS / "nan80_draw.c"),
                    *objs, str(lut), "-lgcc", "-o", str(elf)], check=True)
    subprocess.run(["bash", str(software / "elf2mem.sh"), str(elf), str(BUILD / "nan80_draw")], check=True)
    subprocess.run([args.cross + "size", str(elf)], check=True)


def test_drawings():
    """A few drawings made with draw_digit.py's own preprocessing, plus
    edge cases: blank, saturated, and random noise."""
    from draw_digit import CANVAS, preprocess

    def canvas(*boxes):
        ink = [0] * (CANVAS * CANVAS)
        for top, left, h, w in boxes:
            for r in range(top, top + h):
                for c in range(left, left + w):
                    ink[r * CANVAS + c] = 1
        return preprocess(ink)

    rng = np.random.default_rng(80)
    return {
        "bar (1)": canvas((40, 130, 200, 22)),
        "ring (0)": canvas((40, 80, 22, 120), (218, 80, 22, 120), (40, 80, 200, 22), (40, 178, 200, 22)),
        "seven": canvas((40, 60, 24, 160), (40, 196, 200, 24)),
        "blank": [0] * 784,
        "all 255": [255] * 784,
        "noise": [int(v) for v in rng.integers(0, 256, 784)],
    }


def run_on_pyref(image, frames, max_steps=40_000_000):
    """Feeds each frame (b'D' + 784 bytes) once the previous reply is out.
    Returns (reply lines, display writes)."""
    import pyref

    s = pyref.CpuState()
    s.memory[:len(image)] = image
    lines, pending = [], list(frames)
    for _ in range(max_steps):
        pyref.step(s)
        text = s.uart_tx_log.decode("ascii")
        if text.count("\n") > len(lines):
            lines = text.splitlines()
            if not pending:
                return lines, s.display_log
            s.uart_rx_queue.extend(pending.pop(0))
    raise RuntimeError(f"pyref ran out of steps; output so far: {s.uart_tx_log!r}")


def verify(_args):
    module = parse(EXPORT)
    image = (BUILD / "nan80_draw.bin").read_bytes()
    drawings = test_drawings()
    frames = [b"D" + bytes(p) for p in drawings.values()]
    lines, display = run_on_pyref(image, frames)
    if lines[0] != "READY":
        raise ValueError(f"first line {lines[0]!r}, expected READY")

    fails = 0
    for (name, pixels), line, shown in zip(drawings.items(), lines[1:], display[1:]):
        want = reference_digit(module, pixels)
        f = dict(kv.split("=") for kv in line.split()[0:3] if "=" in kv)
        ok = f.get("DIGIT") == str(want) and shown == (1 << 16) | want
        fails += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name:9} reference={want}  board: {line!r}  display={shown:#07x}")
    if display[0] != 0 or len(lines) != len(frames) + 1:
        fails += 1
        print(f"FAIL: display writes {display}, lines {lines}")

    first = next(iter(drawings.values()))
    (BUILD / "nan80_draw.stimulus.bin").write_bytes(b"D" + bytes(first))
    (BUILD / "nan80_draw.expected.txt").write_text(f"{reference_digit(module, first)}\n", encoding="ascii")
    print(f"{len(frames) - fails}/{len(frames)} drawings bit-exact against the reference")
    sys.exit(1 if fails else 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--llc", default="llc-18")
    b.add_argument("--cross", default="riscv64-unknown-elf-")
    sub.add_parser("verify")
    args = ap.parse_args()
    {"build": build, "verify": verify}[args.cmd](args)


if __name__ == "__main__":
    main()
