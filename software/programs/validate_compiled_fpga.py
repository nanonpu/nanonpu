"""Build one compiler-offload image and compare its FPGA UART capture with pyref."""
import argparse
from pathlib import Path
import struct
import subprocess
import sys

REPO = Path(__file__).resolve().parents[2]
BUILD = REPO / "software" / "programs" / "build"
EXPORT = REPO / "compiler" / "quantize" / "export"
sys.path[:0] = [
    str(REPO / "compiler" / "frontend"),
    str(REPO / "compiler" / "codegen"),
    str(REPO / "software" / "model"),
]


def decode_report(report):
    if len(report) != 45:
        raise ValueError(f"Expected 45 raw UART bytes, received {len(report)}")
    status, prediction, *logits = struct.unpack("<B11i", report)
    if status != 1 or prediction != logits.index(max(logits)):
        raise ValueError(f"Invalid inference report: NPU status={status}, prediction={prediction}")
    return prediction, logits


def run_reference(image, starts):
    import pyref

    class ValidationCpu(pyref.CpuState):
        completed = 0

        def _npu_start(self):
            super()._npu_start()
            if not self.npu_done or self.npu_error:
                raise ValueError("pyref rejected an NPU request")
            self.completed += 1

    cpu = ValidationCpu()
    if len(image) > len(cpu.memory):
        raise ValueError("Program image exceeds shared RAM")
    cpu.memory[:len(image)] = image
    for _ in range(2_000_000):
        pc = cpu.pc
        pyref.step(cpu)
        if cpu.pc == pc:
            break
    else:
        raise ValueError("pyref did not reach the halt loop")
    if cpu.completed != starts:
        raise ValueError(f"Expected {starts} NPU operations, saw {cpu.completed}")
    report = bytes(cpu.uart_tx_log)
    decode_report(report)
    return report


def prepare(args):
    from codegen import MODE_CPU_NPU, emit_llvm_ir
    from frontend import parse
    from ir import MATMUL, NPU

    image = args.input.read_bytes() if args.input else bytes(
        (index * 37 + 19) & 255 for index in range(784)
    )
    if len(image) != 784:
        raise ValueError("Expected 784 bytes of already quantized int8 input")
    module = parse(EXPORT)
    starts = sum(op.kind == MATMUL and op.offload == NPU for op in module.ops)
    if not starts:
        raise ValueError("The export has no NPU-offloaded matrix multiply")

    BUILD.mkdir(parents=True, exist_ok=True)
    expected = BUILD / "nan78.expected.bin"
    expected.unlink(missing_ok=True)
    ir = BUILD / "nan78.ll"
    asm = BUILD / "nan78_infer.s"
    stimulus = BUILD / "nan78_input.s"
    elf = BUILD / "nan78.elf"
    binary = BUILD / "nan78.bin"
    hex_image = BUILD / "nan78.hex"
    ir.write_text(emit_llvm_ir(module, mode=MODE_CPU_NPU), encoding="ascii")
    stimulus.write_text(
        ".section .rodata\n.globl validation_input\nvalidation_input:\n"
        + "".join(".byte " + ",".join(map(str, image[i:i + 16])) + "\n"
                  for i in range(0, len(image), 16)),
        encoding="ascii",
    )
    subprocess.run([args.llc, "-mtriple=riscv32", str(ir), "-o", str(asm)], check=True)
    software = REPO / "software"
    subprocess.run([
        args.cross + "gcc", "-march=rv32i", "-mabi=ilp32", "-mno-relax",
        "-nostdlib", "-T", str(software / "linker.ld"),
        str(software / "startup.s"), str(asm), str(stimulus),
        str(software / "programs" / "nan78_report.S"), "-lgcc", "-o", str(elf),
    ], check=True)
    objcopy = args.cross + "objcopy"
    subprocess.run([objcopy, "-O", "binary", str(elf), str(binary)], check=True)
    report = run_reference(binary.read_bytes(), starts)
    subprocess.run([objcopy, "-O", "verilog", "--verilog-data-width", "4",
                    str(elf), str(hex_image)], check=True)
    expected.write_bytes(report)
    print(f"pyref passed {starts} NPU operations. Prediction and logits: {decode_report(report)}")
    print(f"FPGA image: {hex_image}\nExpected UART capture: {expected}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("prepare")
    build.add_argument("--llc", default="llc")
    build.add_argument("--cross", default="riscv64-unknown-elf-")
    build.add_argument("--input", type=Path, help="784 raw quantized signed bytes")
    check = commands.add_parser("check")
    check.add_argument("capture", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            prepare(args)
        else:
            actual = args.capture.read_bytes()
            observed = decode_report(actual)
            expected = (BUILD / "nan78.expected.bin").read_bytes()
            if actual != expected:
                raise ValueError(f"UART mismatch: expected {expected.hex()}, received {actual.hex()}")
            print(f"UART matches pyref byte-for-byte. Prediction and logits: {observed}")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
