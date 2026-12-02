"""Compiler codegen: internal IR -> LLVM IR — see docs/jira.md NAN-74,
NAN-75, docs/prd.md FR-15, FR-17.

Walks an IRModule (compiler/frontend) and emits textual LLVM IR for a
single-sample (`M = 1`) inference: each `matmul` becomes a vector-times-
matrix integer loop (`int8 x int8 -> int32`, sign-extended), each
`bias_add` an elementwise `i32` add, `relu` an elementwise `smax(x, 0)`,
and `argmax` a reduction over the final `i32` accumulator (scale-invariant,
so no requantization is needed on the last layer's output).

Everything is integer arithmetic -- no floating point anywhere (docs/prd.md
§3's locked decision) -- including between-layer requantization, which
uses a fixed-point multiply + right-shift (the standard integer-only
technique for quantized inference) instead of a float multiply by scale.
`i64` is used for the multiply-before-shift step to avoid overflow; `llc`
legalizes both the `i64` multiply (to a `__muldi3` libcall) and the
variable-amount shift without any backend patching -- confirmed directly
against `llc -mtriple=riscv32` (no M extension: even a plain `i32 mul`
becomes a `__mulsi3` libcall, which is expected and fine, not a defect --
RISC-V extensions beyond RV32I are explicitly out of scope, prd.md §3).

Each `_emit_*` helper takes `pred` (the block control arrives from) and
returns the block name control exits into, so the caller always threads
blocks explicitly rather than relying on an assumed/implicit predecessor
name -- the thing that makes hand-written multi-block LLVM IR easy to get
subtly wrong (a phi's incoming block not actually dominating that edge).

`emit_llvm_ir`'s `mode` argument (NAN-75, FR-17) is the flag that selects
between MODE_CPU_ONLY (every matmul gets the CPU loop above, regardless
of what the IR's own `offload` annotation says -- the fallback build used
for the CPU-only-vs-CPU+NPU speedup comparison, prd.md §4.3 step 5) and
MODE_CPU_NPU (honor each op's `offload`; NPU-marked matmuls get NAN-76's
register-poke lowering below, CPU-marked matmuls still get the loop above).

NAN-76's NPU-offload lowering writes the exact same memory-mapped register
sequence as the hand-written driver (software/programs/npu_driver.S,
NAN-68) and pyref.py's simulator (NAN-66): operand/result addresses and
dimensions, then START, then poll STATUS for DONE or ERROR. `x` (a 1-D
int8[K] vector) is treated as a 1xK matrix, so the NPU's int32[N] result
lands in the exact same accumulator buffer the CPU loop would have
produced, and every op downstream (bias_add/relu/requantize/argmax) is
unaffected by which lowering ran. All NPU-register loads/stores are
`volatile`, since they're synchronized with real hardware (or pyref's
simulated registers) rather than just this function's own locals --
without that, nothing stops `llc` from treating the poll loop's load as
loop-invariant and hoisting it out, which would make the loop never see
DONE and hang.
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "frontend"))
from ir import ARGMAX, BIAS_ADD, CPU, MATMUL, RELU, IRModule, OpIR, TensorIR  # noqa: E402

FIXED_POINT_SHIFT_BITS = 16

# NPU register block (docs/interface_spec.md "NPU registers", NAN-64) --
# kept in sync with software/model/pyref.py's MMIO_NPU_BASE/offsets and
# software/programs/npu_driver.S's .equ constants.
MMIO_NPU_BASE = 0x1000_2000
NPU_CTRL = MMIO_NPU_BASE + 0x00
NPU_STATUS = MMIO_NPU_BASE + 0x04
NPU_SRC_A_ADDR = MMIO_NPU_BASE + 0x08
NPU_SRC_B_ADDR = MMIO_NPU_BASE + 0x0C
NPU_DST_ADDR = MMIO_NPU_BASE + 0x10
NPU_DIM_M = MMIO_NPU_BASE + 0x14
NPU_DIM_K = MMIO_NPU_BASE + 0x18
NPU_DIM_N = MMIO_NPU_BASE + 0x1C
NPU_STATUS_DONE = 0b001
NPU_STATUS_ERROR = 0b100

# docs/jira.md NAN-75, docs/prd.md FR-17: a flag selecting whether every
# NPU-offloadable op gets a CPU-only lowering, or honors the IR's own
# `offload` annotation (NPU ops going to NAN-76's register-poke codegen).
# Closed set, like every other "recognized kind" in this compiler --
# default is cpu_only, since that's the only mode fully implemented today.
MODE_CPU_ONLY = "cpu_only"
MODE_CPU_NPU = "cpu_npu"
KNOWN_MODES = frozenset({MODE_CPU_ONLY, MODE_CPU_NPU})


class CodegenError(ValueError):
    """The IR module doesn't match the shape this codegen can lower."""


def compute_fixed_point_multiplier(ratio: float, shift_bits: int = FIXED_POINT_SHIFT_BITS) -> int:
    """Returns M such that `(x * M) >> shift_bits` approximates `x * ratio`,
    for the small positive ratios this model's layer-to-layer
    requantization produces."""
    if ratio <= 0:
        raise CodegenError(f"requantization ratio must be positive, got {ratio}")
    m = round(ratio * (1 << shift_bits))
    if m <= 0:
        raise CodegenError(f"ratio {ratio} underflows to 0 at {shift_bits}-bit fixed point")
    return m


def _global_name(tensor_name: str) -> str:
    return "@g_" + tensor_name.replace(".bin", "").replace(".", "_")


def _emit_weight_global(tensor: TensorIR) -> str:
    flat = tensor.data.reshape(-1)
    llvm_ty = "i8" if tensor.dtype == "int8" else "i32"
    values = ", ".join(f"{llvm_ty} {int(v)}" for v in flat)
    return f"{_global_name(tensor.name)} = constant [{flat.size} x {llvm_ty}] [{values}]\n"


def _emit_activation_global(name: str, size: int, dtype: str) -> str:
    llvm_ty = "i8" if dtype == "int8" else "i32"
    return f"{_global_name(name)} = global [{size} x {llvm_ty}] zeroinitializer\n"


def _emit_matmul_cpu(pred: str, op: OpIR, k: int, n: int) -> tuple[str, str]:
    """The MODE_CPU_ONLY / fallback lowering for a matmul op, regardless of
    its IR `offload` annotation -- NAN-76 adds the alternative NPU-offload
    lowering (a register-poke sequence) for MODE_CPU_NPU.

    y[j] = sum_k sext(x[k]) * sext(W[k*n+j]) for j in [0,n), k in [0,k).
    x: i8[k] (op.inputs[0]), W: i8[k*n] (op.weight), y: i32[n] (op.output)."""
    x_ptr = _global_name(op.inputs[0])
    w_ptr = _global_name(op.weight)
    y_ptr = _global_name(op.output)
    p = op.name

    ir = f"""
  br label %{p}_outer_check
{p}_outer_check:
  %{p}_j = phi i32 [0, %{pred}], [%{p}_j_next, %{p}_outer_latch]
  %{p}_outer_done = icmp sge i32 %{p}_j, {n}
  br i1 %{p}_outer_done, label %{p}_outer_end, label %{p}_outer_body
{p}_outer_body:
  br label %{p}_inner_check
{p}_inner_check:
  %{p}_k = phi i32 [0, %{p}_outer_body], [%{p}_k_next, %{p}_inner_latch]
  %{p}_acc = phi i32 [0, %{p}_outer_body], [%{p}_acc_next, %{p}_inner_latch]
  %{p}_inner_done = icmp sge i32 %{p}_k, {k}
  br i1 %{p}_inner_done, label %{p}_inner_end, label %{p}_inner_body
{p}_inner_body:
  %{p}_x_addr = getelementptr [{k} x i8], ptr {x_ptr}, i32 0, i32 %{p}_k
  %{p}_x8 = load i8, ptr %{p}_x_addr
  %{p}_x32 = sext i8 %{p}_x8 to i32
  %{p}_w_idx = mul i32 %{p}_k, {n}
  %{p}_w_idx2 = add i32 %{p}_w_idx, %{p}_j
  %{p}_w_addr = getelementptr [{k * n} x i8], ptr {w_ptr}, i32 0, i32 %{p}_w_idx2
  %{p}_w8 = load i8, ptr %{p}_w_addr
  %{p}_w32 = sext i8 %{p}_w8 to i32
  %{p}_prod = mul i32 %{p}_x32, %{p}_w32
  %{p}_acc_next = add i32 %{p}_acc, %{p}_prod
  br label %{p}_inner_latch
{p}_inner_latch:
  %{p}_k_next = add i32 %{p}_k, 1
  br label %{p}_inner_check
{p}_inner_end:
  %{p}_y_addr = getelementptr [{n} x i32], ptr {y_ptr}, i32 0, i32 %{p}_j
  store i32 %{p}_acc, ptr %{p}_y_addr
  br label %{p}_outer_latch
{p}_outer_latch:
  %{p}_j_next = add i32 %{p}_j, 1
  br label %{p}_outer_check
{p}_outer_end:
"""
    return ir, f"{p}_outer_end"


def _emit_matmul_npu(pred: str, op: OpIR, k: int, n: int) -> tuple[str, str]:
    """The MODE_CPU_NPU / NAN-76 lowering for a matmul op annotated
    `offload="npu"`: configure the NPU's memory-mapped registers, start it,
    and poll until it reports DONE or ERROR. x: i8[k] (op.inputs[0]) is
    M=1, K=k; W: i8[k*n] (op.weight) is K=k, N=n, row-major -- the same
    layout `_emit_matmul_cpu` already assumes, so no reshaping is needed.
    The NPU writes its i32[n] result directly into op.output's buffer,
    the same accumulator buffer the CPU lowering would have produced."""
    x_ptr = _global_name(op.inputs[0])
    w_ptr = _global_name(op.weight)
    y_ptr = _global_name(op.output)
    p = op.name

    def _store_reg(addr: int, value_ir: str) -> str:
        return f"  store volatile i32 {value_ir}, ptr inttoptr (i32 {addr} to ptr)\n"

    ir = (
        f"\n"
        f"  %{p}_a_addr = ptrtoint ptr {x_ptr} to i32\n"
        f"  %{p}_b_addr = ptrtoint ptr {w_ptr} to i32\n"
        f"  %{p}_c_addr = ptrtoint ptr {y_ptr} to i32\n"
        + _store_reg(NPU_SRC_A_ADDR, f"%{p}_a_addr")
        + _store_reg(NPU_SRC_B_ADDR, f"%{p}_b_addr")
        + _store_reg(NPU_DST_ADDR, f"%{p}_c_addr")
        + _store_reg(NPU_DIM_M, "1")
        + _store_reg(NPU_DIM_K, str(k))
        + _store_reg(NPU_DIM_N, str(n))
        + _store_reg(NPU_CTRL, "1")
        + f"""  br label %{p}_poll
{p}_poll:
  %{p}_status = load volatile i32, ptr inttoptr (i32 {NPU_STATUS} to ptr)
  %{p}_bits = and i32 %{p}_status, {NPU_STATUS_DONE | NPU_STATUS_ERROR}
  %{p}_finished = icmp ne i32 %{p}_bits, 0
  br i1 %{p}_finished, label %{p}_end, label %{p}_poll
{p}_end:
"""
    )
    return ir, f"{p}_end"


def _emit_elementwise_i32(
    pred: str, name: str, op_kind: str, acc_global: str, bias_global: str | None, n: int
) -> tuple[str, str]:
    p = name
    body = f"""
  br label %{p}_check
{p}_check:
  %{p}_i = phi i32 [0, %{pred}], [%{p}_i_next, %{p}_latch]
  %{p}_done = icmp sge i32 %{p}_i, {n}
  br i1 %{p}_done, label %{p}_end, label %{p}_body
{p}_body:
  %{p}_addr = getelementptr [{n} x i32], ptr {acc_global}, i32 0, i32 %{p}_i
  %{p}_v = load i32, ptr %{p}_addr
"""
    if op_kind == BIAS_ADD:
        body += f"""  %{p}_b_addr = getelementptr [{n} x i32], ptr {bias_global}, i32 0, i32 %{p}_i
  %{p}_b = load i32, ptr %{p}_b_addr
  %{p}_result = add i32 %{p}_v, %{p}_b
"""
    elif op_kind == RELU:
        body += f"""  %{p}_neg = icmp slt i32 %{p}_v, 0
  %{p}_result = select i1 %{p}_neg, i32 0, i32 %{p}_v
"""
    else:
        raise CodegenError(f"_emit_elementwise_i32: unhandled op kind {op_kind!r}")

    body += f"""  store i32 %{p}_result, ptr %{p}_addr
  br label %{p}_latch
{p}_latch:
  %{p}_i_next = add i32 %{p}_i, 1
  br label %{p}_check
{p}_end:
"""
    return body, f"{p}_end"


def _emit_requantize(pred: str, name: str, acc_global: str, out_global: str, n: int, multiplier: int) -> tuple[str, str]:
    """out[i] = clamp(trunc((sext(acc[i]) * multiplier) >> SHIFT), -127, 127),
    acc: i32[n], out: i8[n]. All-integer fixed-point requantization."""
    p = name
    shift = FIXED_POINT_SHIFT_BITS
    ir = f"""
  br label %{p}_check
{p}_check:
  %{p}_i = phi i32 [0, %{pred}], [%{p}_i_next, %{p}_latch]
  %{p}_done = icmp sge i32 %{p}_i, {n}
  br i1 %{p}_done, label %{p}_end, label %{p}_body
{p}_body:
  %{p}_addr = getelementptr [{n} x i32], ptr {acc_global}, i32 0, i32 %{p}_i
  %{p}_acc = load i32, ptr %{p}_addr
  %{p}_acc64 = sext i32 %{p}_acc to i64
  %{p}_prod = mul i64 %{p}_acc64, {multiplier}
  %{p}_shifted = ashr i64 %{p}_prod, {shift}
  %{p}_hi = icmp sgt i64 %{p}_shifted, 127
  %{p}_v1 = select i1 %{p}_hi, i64 127, i64 %{p}_shifted
  %{p}_lo = icmp slt i64 %{p}_v1, -127
  %{p}_v2 = select i1 %{p}_lo, i64 -127, i64 %{p}_v1
  %{p}_out8 = trunc i64 %{p}_v2 to i8
  %{p}_out_addr = getelementptr [{n} x i8], ptr {out_global}, i32 0, i32 %{p}_i
  store i8 %{p}_out8, ptr %{p}_out_addr
  br label %{p}_latch
{p}_latch:
  %{p}_i_next = add i32 %{p}_i, 1
  br label %{p}_check
{p}_end:
"""
    return ir, f"{p}_end"


def _emit_argmax(pred: str, name: str, acc_global: str, n: int) -> tuple[str, str]:
    """Returns (block_text, end_block); the result value is `%{name}_result`
    in `end_block`, the index (i32) of the largest element of acc: i32[n]."""
    p = name
    ir = f"""
  br label %{p}_preheader
{p}_preheader:
  %{p}_first = load i32, ptr {acc_global}
  br label %{p}_check
{p}_check:
  %{p}_i = phi i32 [1, %{p}_preheader], [%{p}_i_next, %{p}_latch]
  %{p}_best_idx = phi i32 [0, %{p}_preheader], [%{p}_best_idx_next, %{p}_latch]
  %{p}_best_val = phi i32 [%{p}_first, %{p}_preheader], [%{p}_best_val_next, %{p}_latch]
  %{p}_done = icmp sge i32 %{p}_i, {n}
  br i1 %{p}_done, label %{p}_end, label %{p}_body
{p}_body:
  %{p}_addr = getelementptr [{n} x i32], ptr {acc_global}, i32 0, i32 %{p}_i
  %{p}_v = load i32, ptr %{p}_addr
  %{p}_better = icmp sgt i32 %{p}_v, %{p}_best_val
  %{p}_best_val_next = select i1 %{p}_better, i32 %{p}_v, i32 %{p}_best_val
  %{p}_best_idx_next = select i1 %{p}_better, i32 %{p}_i, i32 %{p}_best_idx
  br label %{p}_latch
{p}_latch:
  %{p}_i_next = add i32 %{p}_i, 1
  br label %{p}_check
{p}_end:
  %{p}_result = phi i32 [%{p}_best_idx, %{p}_check]
"""
    return ir, f"{p}_end"


def emit_llvm_ir(module: IRModule, function_name: str = "infer", mode: str = MODE_CPU_ONLY) -> str:
    """Emits a full .ll text module: global weight/bias constants, global
    activation buffers (including the model's `input` tensor -- the caller
    writes a test image there before invoking @infer), and one function
    `define i32 @<function_name>()` returning the predicted class index.

    `mode` (docs/prd.md FR-17) selects between MODE_CPU_ONLY (every matmul
    gets the CPU loop lowering, regardless of its IR `offload` annotation
    -- the fallback build for the CPU-only-vs-CPU+NPU speedup comparison,
    prd.md §4.3 step 5) and MODE_CPU_NPU (honor each op's own `offload`:
    "cpu" ops get the CPU loop, "npu" ops get NAN-76's register-poke
    lowering, `_emit_matmul_npu`).
    """
    if mode not in KNOWN_MODES:
        raise CodegenError(f"emit_llvm_ir: unrecognized mode {mode!r}, expected one of {KNOWN_MODES}")

    globals_ir = []
    for tensor in module.tensors.values():
        if tensor.data is not None:
            globals_ir.append(_emit_weight_global(tensor))
        else:
            globals_ir.append(_emit_activation_global(tensor.name, tensor.shape[0], tensor.dtype))

    # Intermediate matmul-output (i32 accumulator) buffers, one per matmul op.
    for op in module.ops:
        if op.kind == MATMUL:
            n = module.tensors[op.weight].shape[1]
            globals_ir.append(_emit_activation_global(op.output, n, "int32"))

    body_blocks = []
    pred = "entry"
    result_value = None

    ops = module.ops
    for idx, op in enumerate(ops):
        if op.kind == MATMUL:
            w = module.tensors[op.weight]
            k, n = w.shape
            if mode == MODE_CPU_ONLY or op.offload == CPU:
                ir, pred = _emit_matmul_cpu(pred, op, k, n)
            else:
                ir, pred = _emit_matmul_npu(pred, op, k, n)
            body_blocks.append(ir)

        elif op.kind == BIAS_ADD:
            bias = module.tensors[op.bias]
            n = bias.shape[0]
            # The accumulator this bias adds into is the preceding matmul's output.
            prev_matmul = next(o for o in reversed(ops[:idx]) if o.kind == MATMUL)
            acc_global = _global_name(prev_matmul.output)
            ir, pred = _emit_elementwise_i32(
                pred, op.name, BIAS_ADD, acc_global, _global_name(op.bias), n
            )
            body_blocks.append(ir)

        elif op.kind == RELU:
            prev_matmul = next(o for o in reversed(ops[:idx]) if o.kind == MATMUL)
            acc_global = _global_name(prev_matmul.output)
            n = module.tensors[prev_matmul.weight].shape[1]
            ir, pred = _emit_elementwise_i32(pred, op.name, RELU, acc_global, None, n)
            body_blocks.append(ir)

            # If the NEXT op is another matmul, requantize this layer's
            # i32 accumulator down to that matmul's declared int8 input.
            next_op = ops[idx + 1] if idx + 1 < len(ops) else None
            if next_op is not None and next_op.kind == MATMUL:
                in_tensor = module.tensors[next_op.inputs[0]]
                prev_bias = next(o for o in reversed(ops[:idx]) if o.kind == BIAS_ADD)
                bias_scale = module.tensors[prev_bias.bias].scale
                ratio = bias_scale / in_tensor.scale
                multiplier = compute_fixed_point_multiplier(ratio)
                ir, pred = _emit_requantize(
                    pred, f"{op.name}_requant", acc_global, _global_name(in_tensor.name), n, multiplier
                )
                body_blocks.append(ir)

        elif op.kind == ARGMAX:
            prev_matmul = next(o for o in reversed(ops[:idx]) if o.kind == MATMUL)
            acc_global = _global_name(prev_matmul.output)
            n = module.tensors[prev_matmul.weight].shape[1]
            ir, pred = _emit_argmax(pred, op.name, acc_global, n)
            body_blocks.append(ir)
            result_value = f"%{op.name}_result"

        else:
            raise CodegenError(f"emit_llvm_ir: unhandled op kind {op.kind!r}")

    if result_value is None:
        raise CodegenError("op graph produced no argmax result to return")

    # Each body_blocks[i] opens with its own "br label %X" bridging
    # instruction (see the module docstring), so that line becomes
    # `entry`'s terminator by simple textual concatenation -- no separate
    # branch needs to be written here.
    function_ir = (
        f"define i32 @{function_name}() {{\n"
        f"entry:\n"
        + "".join(body_blocks)
        + f"  ret i32 {result_value}\n"
        + "}\n"
    )

    return "".join(globals_ir) + "\n" + function_ir
