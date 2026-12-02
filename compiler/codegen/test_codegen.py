"""Tests for codegen.py — see docs/jira.md NAN-74, docs/prd.md FR-15.

Three layers:
  - unit tests for the fixed-point multiplier helper
  - IR-validity tests (opt's verifier, then unmodified `llc -mtriple=riscv32`)
    against the real committed export, skipped if no LLVM tools are found
  - a full end-to-end test: emit IR, lower it, link it with a tiny C driver
    and software/startup.s via this project's own RISC-V toolchain
    (NAN-61's flow), run the resulting image through pyref.py, and check
    the predicted digit matches quantize.py's own reference -- skipped if
    no RISC-V toolchain is found.
"""

import pathlib
import shutil
import subprocess
import sys

import numpy as np
import pytest

from codegen import MODE_CPU_NPU, MODE_CPU_ONLY, CodegenError, compute_fixed_point_multiplier, emit_llvm_ir
from ir import ARGMAX, BIAS_ADD, CPU, MATMUL, NPU, IRModule, OpIR, TensorIR

FRONTEND_DIR = pathlib.Path(__file__).parent.parent / "frontend"
QUANTIZE_DIR = pathlib.Path(__file__).parent.parent / "quantize"
REPO_ROOT = pathlib.Path(__file__).parent.parent.parent
sys.path.insert(0, str(FRONTEND_DIR))
sys.path.insert(0, str(QUANTIZE_DIR))
sys.path.insert(0, str(REPO_ROOT / "software" / "model"))

from frontend import parse  # noqa: E402

REAL_EXPORT_DIR = QUANTIZE_DIR / "export"


def _find_tool(names: list[str], extra_dirs: list[str]) -> str | None:
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    for d in extra_dirs:
        for name in names:
            candidate = pathlib.Path(d) / name
            if candidate.exists():
                return str(candidate)
    return None


_LLC = _find_tool(["llc"], ["/opt/homebrew/opt/llvm/bin", "/usr/local/opt/llvm/bin"])
_OPT = _find_tool(["opt"], ["/opt/homebrew/opt/llvm/bin", "/usr/local/opt/llvm/bin"])
_RISCV_GCC = _find_tool(["riscv32-unknown-elf-gcc", "riscv64-elf-gcc"], [])


# ---------------------------------------------------------------------------
# compute_fixed_point_multiplier
# ---------------------------------------------------------------------------


def test_fixed_point_multiplier_approximates_ratio():
    ratio = 0.00024056
    m = compute_fixed_point_multiplier(ratio, shift_bits=16)
    approx = m / (1 << 16)
    assert abs(approx - ratio) / ratio < 0.05  # within 5%


def test_fixed_point_multiplier_rejects_nonpositive_ratio():
    with pytest.raises(CodegenError):
        compute_fixed_point_multiplier(0.0)
    with pytest.raises(CodegenError):
        compute_fixed_point_multiplier(-1.0)


def test_fixed_point_multiplier_rejects_underflow():
    with pytest.raises(CodegenError):
        compute_fixed_point_multiplier(1e-30, shift_bits=16)


# ---------------------------------------------------------------------------
# IR validity against the real committed export
# ---------------------------------------------------------------------------


def test_emits_ir_containing_expected_functions_and_globals():
    module = parse(REAL_EXPORT_DIR)
    ir_text = emit_llvm_ir(module)
    assert "define i32 @infer()" in ir_text
    assert "@g_fc1_weight_int8" in ir_text
    assert "@g_fc2_weight_int8" in ir_text
    assert "@g_input" in ir_text
    assert "@g_hidden" in ir_text
    # No floating point anywhere (prd.md §3's locked decision).
    assert "float" not in ir_text
    assert "double" not in ir_text
    assert "fadd" not in ir_text
    assert "fmul" not in ir_text


@pytest.mark.skipif(_OPT is None, reason="no LLVM opt found")
def test_emitted_ir_passes_opt_verifier(tmp_path):
    module = parse(REAL_EXPORT_DIR)
    ir_path = tmp_path / "infer.ll"
    ir_path.write_text(emit_llvm_ir(module))
    result = subprocess.run(
        [_OPT, "-passes=verify", "-S", str(ir_path), "-o", str(tmp_path / "verified.ll")],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"opt verifier rejected the IR:\n{result.stderr}"


@pytest.mark.skipif(_LLC is None, reason="no LLVM llc found")
def test_unmodified_llc_lowers_to_riscv32(tmp_path):
    """The literal acceptance criterion: unmodified llc -mtriple=riscv32
    lowers the emitted IR to RV32I assembly, no manual patching."""
    module = parse(REAL_EXPORT_DIR)
    ir_path = tmp_path / "infer.ll"
    ir_path.write_text(emit_llvm_ir(module))
    asm_path = tmp_path / "infer.s"
    result = subprocess.run(
        [_LLC, "-mtriple=riscv32", str(ir_path), "-o", str(asm_path)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"llc rejected the IR:\n{result.stderr}"
    asm = asm_path.read_text()
    assert "rv32i" in asm  # confirms the base-ISA-only target, no M/F extensions assumed
    assert "@infer" in asm or "infer:" in asm


# ---------------------------------------------------------------------------
# Full end-to-end: compile, link, run through pyref, check against the
# quantize.py reference on real MNIST test images.
# ---------------------------------------------------------------------------


def _quantize_image(image_flat: np.ndarray, input_scale: float) -> np.ndarray:
    return np.clip(np.round(image_flat / input_scale), -127, 127).astype(np.int8)


@pytest.mark.skipif(_LLC is None or _RISCV_GCC is None, reason="needs llc and a RISC-V toolchain")
def test_compiled_binary_matches_quantized_reference(tmp_path):
    import quantize as q
    import pyref
    from train import get_mnist_datasets

    module = parse(REAL_EXPORT_DIR)
    ir_path = tmp_path / "infer.ll"
    ir_path.write_text(emit_llvm_ir(module))
    asm_path = tmp_path / "infer.s"
    subprocess.run([_LLC, "-mtriple=riscv32", str(ir_path), "-o", str(asm_path)], check=True)

    _, test_set = get_mnist_datasets()
    input_scale = module.tensors["input"].scale
    w1, b1 = module.tensors["fc1_weight_int8.bin"], module.tensors["fc1_bias_int32.bin"]
    w2, b2 = module.tensors["fc2_weight_int8.bin"], module.tensors["fc2_bias_int32.bin"]
    hidden_scale = module.tensors["hidden"].scale

    libgcc = subprocess.run(
        [_RISCV_GCC, "-print-libgcc-file-name", "-march=rv32i", "-mabi=ilp32"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()

    sample_indices = [0, 1, 2, 3, 4]
    for idx in sample_indices:
        img, label = test_set[idx]
        x = img.view(-1).numpy()
        x_q = _quantize_image(x, input_scale)

        header_path = tmp_path / f"test_image_{idx}.h"
        header_path.write_text(
            f"const signed char TEST_IMAGE_{idx}[784] = {{"
            + ",".join(str(int(v)) for v in x_q) + "};\n"
        )
        driver_path = tmp_path / f"driver_{idx}.c"
        driver_path.write_text(
            f'#include "test_image_{idx}.h"\n'
            "extern signed char g_input[784];\n"
            "extern int infer(void);\n"
            "volatile int predicted_digit;\n"
            "int main(void) {\n"
            f"    for (int i = 0; i < 784; i++) g_input[i] = TEST_IMAGE_{idx}[i];\n"
            "    predicted_digit = infer();\n"
            "    return 0;\n"
            "}\n"
        )
        elf_path = tmp_path / f"infer_{idx}.elf"
        subprocess.run(
            [
                _RISCV_GCC, "-march=rv32i", "-mabi=ilp32", "-nostdlib", "-nostartfiles",
                "-ffreestanding", "-O2",
                "-Wl,-T," + str(REPO_ROOT / "software" / "linker.ld"),
                str(REPO_ROOT / "software" / "startup.s"), str(asm_path), str(driver_path), libgcc,
                "-o", str(elf_path),
            ],
            check=True, capture_output=True, text=True,
        )

        nm_out = subprocess.run(
            [_RISCV_GCC.replace("gcc", "nm"), str(elf_path)], capture_output=True, text=True, check=True
        ).stdout
        addr = None
        for line in nm_out.splitlines():
            if line.endswith("predicted_digit"):
                addr = int(line.split()[0], 16)
        assert addr is not None, "predicted_digit symbol not found in linked ELF"

        bin_path = tmp_path / f"infer_{idx}.bin"
        subprocess.run(
            [str(REPO_ROOT / "software" / "elf2mem.sh"), str(elf_path), str(tmp_path / f"infer_{idx}")],
            check=True, capture_output=True, text=True,
        )
        image_bytes = bin_path.read_bytes()

        state = pyref.CpuState()
        state.memory[: len(image_bytes)] = image_bytes
        for _ in range(2_000_000):
            pc_before = state.pc
            pyref.step(state)
            if state.pc == pc_before:
                break
        compiled_prediction = int.from_bytes(
            state.memory[addr : addr + 4], "little", signed=True
        )

        logits = q.quantized_forward(
            x[None, :], w1.data, b1.data, b1.scale, w2.data, b2.data, b2.scale, input_scale, hidden_scale
        )
        reference_prediction = int(logits.argmax())

        assert compiled_prediction == reference_prediction, (
            f"sample {idx}: compiled={compiled_prediction}, reference={reference_prediction}"
        )


# ---------------------------------------------------------------------------
# Flag-selectable CPU-only vs. CPU+NPU mode (NAN-75, prd.md FR-17)
# ---------------------------------------------------------------------------


def _minimal_single_matmul_module(offload: str) -> IRModule:
    """A trivial one-matmul-then-argmax module, with the matmul's offload
    annotation set to whatever the caller wants to test."""
    w = TensorIR(
        name="w.bin", shape=[2, 2], dtype="int8", scale=0.1, zero_point=0,
        data=np.array([[1, 2], [3, 4]], dtype=np.int8),
    )
    x = TensorIR(name="input", shape=[2], dtype="int8", scale=0.1, zero_point=0)
    ops = [
        OpIR(kind=MATMUL, name="mm", offload=offload, inputs=["input", "w.bin"], output="mm_acc", weight="w.bin"),
        OpIR(kind=ARGMAX, name="am", offload=CPU, inputs=[], output=None),
    ]
    return IRModule(ops=ops, tensors={"w.bin": w, "input": x})


def test_default_mode_is_cpu_only():
    module = parse(REAL_EXPORT_DIR)
    default_ir = emit_llvm_ir(module)
    explicit_ir = emit_llvm_ir(module, mode=MODE_CPU_ONLY)
    assert default_ir == explicit_ir


def test_rejects_unrecognized_mode():
    module = parse(REAL_EXPORT_DIR)
    with pytest.raises(CodegenError, match="unrecognized mode"):
        emit_llvm_ir(module, mode="gpu_offload")


def test_cpu_only_mode_lowers_npu_marked_matmul_on_cpu_anyway():
    """The whole point of the fallback: mode=cpu_only ignores the IR's own
    offload annotation and always uses the CPU loop."""
    module = _minimal_single_matmul_module(offload=NPU)
    ir_text = emit_llvm_ir(module, mode=MODE_CPU_ONLY)
    assert "define i32 @infer()" in ir_text
    assert "@g_w" in ir_text  # the CPU matmul loop references the weight global directly


def test_cpu_npu_mode_still_lowers_cpu_marked_matmul_on_cpu():
    module = _minimal_single_matmul_module(offload=CPU)
    ir_text = emit_llvm_ir(module, mode=MODE_CPU_NPU)
    assert "define i32 @infer()" in ir_text


def test_cpu_npu_mode_lowers_npu_marked_matmul_to_register_pokes():
    """NAN-76: an npu-offloaded matmul under mode=cpu_npu gets the register-
    poke lowering, not the CPU loop, and pokes every register in
    docs/interface_spec.md's NPU-registers table."""
    module = _minimal_single_matmul_module(offload=NPU)
    ir_text = emit_llvm_ir(module, mode=MODE_CPU_NPU)
    assert "define i32 @infer()" in ir_text
    # The CPU loop's per-element getelementptr/load dance over the weight
    # global should be absent; only its address is taken (ptrtoint).
    assert f"getelementptr [{4} x i8], ptr @g_w" not in ir_text
    assert "ptrtoint ptr @g_w to i32" in ir_text
    for addr in (0x10002008, 0x1000200C, 0x10002010, 0x10002014, 0x10002018, 0x1000201C, 0x10002000):
        assert f"inttoptr (i32 {addr} to ptr)" in ir_text
    assert f"store volatile i32 1, ptr inttoptr (i32 {0x10002000} to ptr)" in ir_text  # NPU_CTRL = START
    assert f"load volatile i32, ptr inttoptr (i32 {0x10002004} to ptr)" in ir_text  # NPU_STATUS


@pytest.mark.skipif(_LLC is None, reason="no LLVM llc found")
def test_cpu_only_mode_on_real_export_still_lowers_via_llc(tmp_path):
    """The real demo model's matmuls are all offload=npu in the IR; confirm
    the cpu_only fallback still produces valid, llc-lowerable IR for it --
    this is the actual "CPU-only binary" build FR-17 asks for."""
    module = parse(REAL_EXPORT_DIR)
    ir_path = tmp_path / "infer_cpu_only.ll"
    ir_path.write_text(emit_llvm_ir(module, mode=MODE_CPU_ONLY))
    result = subprocess.run(
        [_LLC, "-mtriple=riscv32", str(ir_path), "-o", str(tmp_path / "infer_cpu_only.s")],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, f"llc rejected the cpu_only build:\n{result.stderr}"


@pytest.mark.skipif(_LLC is None, reason="no LLVM llc found")
def test_cpu_npu_mode_on_real_export_lowers_via_llc(tmp_path):
    """NAN-76: the real demo model's matmuls are offload=npu, so this is the
    actual "CPU+NPU binary" build FR-16/FR-17 ask for -- confirm unmodified
    llc still lowers it with no manual patching (no custom opcode, prd.md
    §3's locked decision)."""
    module = parse(REAL_EXPORT_DIR)
    ir_path = tmp_path / "infer_cpu_npu.ll"
    ir_path.write_text(emit_llvm_ir(module, mode=MODE_CPU_NPU))
    result = subprocess.run(
        [_LLC, "-mtriple=riscv32", str(ir_path), "-o", str(tmp_path / "infer_cpu_npu.s")],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, f"llc rejected the cpu_npu build:\n{result.stderr}"


@pytest.mark.skipif(_LLC is None or _RISCV_GCC is None, reason="needs llc and a RISC-V toolchain")
def test_npu_offload_binary_matches_quantized_reference(tmp_path):
    """Full NAN-76 validation against NAN-66's simulator (prd.md's locked
    decision: compiler/NPU-driver work validates against pyref's simulated
    NPU register model before real RTL, docs/prd.md §3): emit IR in
    mode=cpu_npu, lower it, link it, run it through pyref.py (which
    executes the register-poke sequence against its NPU simulator, not the
    CPU loop), and check the predicted digit matches quantize.py's own
    reference -- the same end-to-end shape as
    test_compiled_binary_matches_quantized_reference, but exercising the
    NPU-offload codegen path instead of the CPU-only fallback."""
    import quantize as q
    import pyref
    from train import get_mnist_datasets

    module = parse(REAL_EXPORT_DIR)
    ir_path = tmp_path / "infer_npu.ll"
    ir_path.write_text(emit_llvm_ir(module, mode=MODE_CPU_NPU))
    asm_path = tmp_path / "infer_npu.s"
    subprocess.run([_LLC, "-mtriple=riscv32", str(ir_path), "-o", str(asm_path)], check=True)

    _, test_set = get_mnist_datasets()
    input_scale = module.tensors["input"].scale
    w1, b1 = module.tensors["fc1_weight_int8.bin"], module.tensors["fc1_bias_int32.bin"]
    w2, b2 = module.tensors["fc2_weight_int8.bin"], module.tensors["fc2_bias_int32.bin"]
    hidden_scale = module.tensors["hidden"].scale

    libgcc = subprocess.run(
        [_RISCV_GCC, "-print-libgcc-file-name", "-march=rv32i", "-mabi=ilp32"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()

    sample_indices = [0, 1, 2, 3, 4]
    for idx in sample_indices:
        img, label = test_set[idx]
        x = img.view(-1).numpy()
        x_q = _quantize_image(x, input_scale)

        header_path = tmp_path / f"npu_test_image_{idx}.h"
        header_path.write_text(
            f"const signed char TEST_IMAGE_{idx}[784] = {{"
            + ",".join(str(int(v)) for v in x_q) + "};\n"
        )
        driver_path = tmp_path / f"npu_driver_{idx}.c"
        driver_path.write_text(
            f'#include "npu_test_image_{idx}.h"\n'
            "extern signed char g_input[784];\n"
            "extern int infer(void);\n"
            "volatile int predicted_digit;\n"
            "int main(void) {\n"
            f"    for (int i = 0; i < 784; i++) g_input[i] = TEST_IMAGE_{idx}[i];\n"
            "    predicted_digit = infer();\n"
            "    return 0;\n"
            "}\n"
        )
        elf_path = tmp_path / f"infer_npu_{idx}.elf"
        subprocess.run(
            [
                _RISCV_GCC, "-march=rv32i", "-mabi=ilp32", "-nostdlib", "-nostartfiles",
                "-ffreestanding", "-O2",
                "-Wl,-T," + str(REPO_ROOT / "software" / "linker.ld"),
                str(REPO_ROOT / "software" / "startup.s"), str(asm_path), str(driver_path), libgcc,
                "-o", str(elf_path),
            ],
            check=True, capture_output=True, text=True,
        )

        nm_out = subprocess.run(
            [_RISCV_GCC.replace("gcc", "nm"), str(elf_path)], capture_output=True, text=True, check=True
        ).stdout
        addr = None
        for line in nm_out.splitlines():
            if line.endswith("predicted_digit"):
                addr = int(line.split()[0], 16)
        assert addr is not None, "predicted_digit symbol not found in linked ELF"

        bin_path = tmp_path / f"infer_npu_{idx}.bin"
        subprocess.run(
            [str(REPO_ROOT / "software" / "elf2mem.sh"), str(elf_path), str(tmp_path / f"infer_npu_{idx}")],
            check=True, capture_output=True, text=True,
        )
        image_bytes = bin_path.read_bytes()

        state = pyref.CpuState()
        state.memory[: len(image_bytes)] = image_bytes
        for _ in range(2_000_000):
            pc_before = state.pc
            pyref.step(state)
            if state.pc == pc_before:
                break
        compiled_prediction = int.from_bytes(
            state.memory[addr : addr + 4], "little", signed=True
        )

        logits = q.quantized_forward(
            x[None, :], w1.data, b1.data, b1.scale, w2.data, b2.data, b2.scale, input_scale, hidden_scale
        )
        reference_prediction = int(logits.argmax())

        assert compiled_prediction == reference_prediction, (
            f"sample {idx}: compiled={compiled_prediction}, reference={reference_prediction}"
        )
