# Compiler & toolchain

Owner: Sharib. Covers `compiler/` (`quantize/`, `frontend/`, `codegen/`)
and the toolchain-adjacent parts of `software/` (`linker.ld`, `startup.s`,
`elf2mem.sh`, `model/pyref.py`).

## What's built right now

`compiler/quantize/` has the demo model (NAN-71) and its quantization
export (NAN-72). `model.py` defines `DigitClassifier`, a two-layer MLP
(784 → 16 ReLU → 10 logits, argmax = predicted digit) — no conv or
pooling, so it only needs ops the frontend already plans to support.
`train.py` trains it on MNIST; `quantize.py` loads that checkpoint (or
trains fresh if none exists), quantizes every weight/bias/activation
tensor **per-tensor symmetric, zero_point always 0**, and exports flat
int8/int32 blobs + a JSON metadata header (op graph order, NPU- vs.
CPU-offloaded ops, per-tensor scale/zero-point) to `export/`, matching
`prd.md` §8.3. Results in `BASELINE.md`: **93.61%** float32 → **93.58%**
quantized (−0.03 pp), weights **12.4 KiB** of the 64 KiB main-memory
budget.

`compiler/frontend/` (NAN-73) parses that export into the internal IR
(`ir.py`'s `IRModule`: an ordered list of `OpIR` over a flat `TensorIR`
table — deliberately just a linear chain, not a general dataflow graph,
since the demo model's op graph has no branches). `frontend.parse(export_dir)`
validates every op kind, offload target, dtype, and tensor reference as it
goes — an op or reference this frontend doesn't recognize is a parse
error, not a best-effort guess.

`compiler/codegen/` (NAN-74) emits LLVM IR from that internal IR:
`codegen.emit_llvm_ir(module)` walks the op sequence and lowers each
`matmul` to an integer vector-times-matrix loop (`int8 x int8 -> int32`,
sign-extended), `bias_add` to an elementwise `i32` add, `relu` to an
elementwise clamp-at-zero, and the final `argmax` to a reduction — all
pure integer arithmetic (`prd.md` §3's no-floating-point decision),
including between-layer requantization, which uses a fixed-point multiply
+ right-shift instead of a float multiply by scale. Verified three ways:
the emitted IR passes `opt`'s verifier, unmodified `llc -mtriple=riscv32`
lowers it to RV32I assembly with no backend patching, and — the strongest
check — the actual compiled, linked, RV32I binary, run through
`pyref.py`, produces the same predicted digit as `quantize.py`'s own
quantized reference on real MNIST test images.

`emit_llvm_ir`'s `mode` flag (NAN-75, FR-17) selects `MODE_CPU_ONLY`
(default — every matmul gets the CPU loop above, regardless of its IR
`offload` annotation: the fallback build for the CPU-only-vs-CPU+NPU
speedup comparison, `prd.md` §4.3 step 5) or `MODE_CPU_NPU` (honors each
op's own `offload`; NPU-marked matmuls get NAN-76's register-poke
lowering below, CPU-marked matmuls still get the CPU loop).

NAN-76's NPU-offload codegen (`_emit_matmul_npu`, FR-16) writes the exact
register sequence `interface_spec.md`'s NPU-registers table defines — the
same one the hand-written driver (`software/programs/npu_driver.S`,
NAN-68) and `pyref.py`'s simulator (NAN-66) already use: `ptrtoint` the
operand/result globals to get their link-time addresses, store those plus
`M=1`/`K`/`N` into the config registers, write `NPU_CTRL`'s START bit,
then poll `NPU_STATUS` for DONE or ERROR. The result lands in the exact
same `i32[n]` accumulator buffer the CPU loop would have produced, so
every downstream op (bias_add/relu/requantize/argmax) is unaffected by
which lowering ran. Every NPU-register load/store is `volatile` — without
that, nothing stops `llc` from hoisting the poll loop's load as
loop-invariant, which would make the loop never observe DONE and hang.
Validated against NAN-66's simulator first (`pytest
compiler/codegen/::test_npu_offload_binary_matches_quantized_reference`,
an end-to-end compile-link-run through `pyref.py` on real MNIST images,
same shape as the CPU-only check above); real-RTL re-validation is
NAN-78/G4.

**NAN-77 (FR-18)** formalizes that pairing: both end-to-end checks share
one helper, `_validate_mode_against_pyref(mode, tmp_path)`, and
`test_fr18_gate_both_modes_validated_against_pyref_before_fpga` runs it
for both `MODE_CPU_ONLY` and `MODE_CPU_NPU` side by side — the literal FR-18
acceptance check ("the compiler's generated assembly/binary is validated
against pyref.py... before it is trusted on real FPGA hardware") as one
named gate, rather than two separately-named tests that happen to cover
both modes.

### NAN-78 FPGA comparison

Run `python software/programs/validate_compiled_fpga.py prepare` with
NumPy, LLVM `llc`, and an RV32I-capable GCC/binutils toolchain on PATH.
Use `--cross riscv32-unknown-elf-` if that is your tool prefix. The default
input is a deterministic signed-byte test pattern. To use a quantized
image instead, pass `--input` with a file containing 784 raw int8 bytes.

The script builds the committed classifier in NPU-offload mode, links the
UART report program, and runs the binary in `pyref`. It saves the matching
`nan78.hex` and `nan78.expected.bin` under `software/programs/build/`.
The expected report contains the NPU status byte, the signed int32 digit,
and ten signed int32 logits, with words in little-endian order.

1. Run `make -C tb/fpga_top PROGRAM=nan78` to compare the FPGA
   top-level RTL's serial output with the same report in simulation.
2. Run `bash fpga/build.sh nan78`. With the Basys 3 USB connection,
   program it using `vivado -mode batch -source fpga/program.tcl`.
3. Capture 45 raw bytes from reset at 115200 baud, 8N1. Run
   `python software/programs/validate_compiled_fpga.py check capture.bin`
   to verify the board output against the reference from the same build.

### NAN-79 end-to-end demo (`prd.md` FR-20, the Full tier's "done" condition)

`run_digit_demo.py prepare` is the same compile→link→pyref pipeline as
NAN-78's `validate_compiled_fpga.py`, but it picks a **real held-out MNIST
test image** (the first one in `test_set[:20]` the quantized reference
already classifies correctly — the demo shows a right answer, not a lucky
one) instead of a synthetic byte pattern, and the linked program
(`nan79_demo.S`) prints something a person reads directly off a serial
terminal: `DIGIT=<n>\n`, not a binary status/logits report. It writes
`nan79_demo.hex` and `nan79_demo.expected.txt` to `software/programs/build/`,
after confirming `pyref.py` prints exactly that text for the image it
picked.

1. Run `make -C tb/fpga_top PROGRAM=nan79_demo` to run the same image
   against the real NPU/CPU RTL in `fpga_top` instead of `pyref`'s
   software model.
2. Run `bash fpga/build.sh nan79_demo`, then program the board with
   `vivado -mode batch -source fpga/program.tcl`.
3. Open a 115200 8N1 serial terminal and reset the board — it should
   print `DIGIT=<n>\n` once. `python software/programs/run_digit_demo.py
   check capture.txt` compares a captured line against the expected text.

Needs an RV32I-capable toolchain and LLVM `llc`, same as NAN-78's script
(`--cross`/`--llc` flags). Steps 2–3 need the physical Basys 3 and Vivado
on a machine with USB access to it — this repo's tooling prepares
everything up to that point and verifies it against `pyref.py`, but
actually programming the board and reading its UART output is the one
step that has to happen on hardware, by hand.

`software/model/pyref.py` (NAN-62, FR-06; NPU registers NAN-66, FR-08) is
a complete RV32I interpreter: every opcode `rtl/control.sv` recognizes
(R/I/S/B/U/J, all ALU ops, loads/stores with sign/zero extension,
branches, jal/jalr, lui/auipc), plus the full MMIO window (UART
TXDATA/STATUS/RXDATA, the 64-bit cycle counter, and the NPU register block,
`interface_spec.md` §8). `run()` returns a `(pc, rd, value)` trace of every
committed register write (x0 writes never appear, matching `regfile.sv`),
meant to be diffed directly against an RTL simulation trace. An encoding
`control.sv` doesn't recognize is a silent NOP here too — same as real
hardware, not a crash. It does **not** yet model the official riscv-tests
tohost/fromhost convention (NAN-58's concern when it integrates that
suite).

The NPU register block runs START's matmul synchronously the instant it's
requested, rather than modeling busy-for-N-cycles timing — the same
"infinitely fast" convention already used for the UART (`tx_busy` is
always 0 here too). The point (FR-08) is letting the compiler and the
hand-written driver validate correctness against something before real NPU
RTL exists, not cycle-accurate timing. Validation (positive dimensions, A/
B/C all inside the 64 KiB window, C disjoint from both inputs) and the
int8×int8→int32 accumulation match `interface_spec.md` §8's NPU-registers
section exactly, including its worked example.

The toolchain plumbing is done (NAN-61, FR-05): `software/linker.ld`
places `.text`/`.rodata`/`.data`/`.bss` in the 64 KiB RAM region and
exports `_stack_top`/`_bss_start`/`_bss_end`; `software/startup.s` sets
`sp`, zeroes `.bss`, and calls `main`; `software/elf2mem.sh` converts a
linked ELF into both the flat binary `pyref.py` expects and a word-wide
Verilog hex file for `data_mem.sv`'s eventual `$readmemh` load. Verified
end to end (compile → link → convert → reload) with a throwaway smoke-test
program; the real hand-written test programs land in
`software/programs/` as NAN-60/NAN-68 reach them.

Per `prd.md` §7.2, most of this area doesn't wait on hardware:
quantization (NAN-71/72), the frontend/LLVM-IR path (NAN-73/74/75), and
now the NPU-offload codegen (NAN-76) all validate against `pyref.py`'s
simulated NPU register model (NAN-66) rather than real RTL — only the very
last validation (NAN-78, gate G4) needs real NPU silicon.

### NAN-80 draw-a-digit demo and benchmark (`prd.md` FR-21)

`software/programs/build_nan80.py build` compiles the exported model twice
with this compiler: `MODE_CPU_NPU` as `infer_npu` and `MODE_CPU_ONLY` as
`infer_cpu`. Each IR's `@g_*` globals are renamed (`@g_npu_*`, `@g_cpu_*`)
so both link into one image. It also generates `pixel_lut` (byte 0..255 →
int8 input, the same float32 `p/255` quantization as `quantize.py`) and
links both with `nan80_draw.c` into `build/nan80_draw.{elf,bin,hex}`.

`nan80_draw.c` prints `READY`, then loops: it waits for `D` plus 784 pixel
bytes over UART (1 s timeout per byte), runs both builds, timing each with
the §8.2 cycle counter, writes the digit to the DISPLAY register, and
replies `DIGIT=<d> NPU=<cycles> CPU=<cycles>`. It replies `MISMATCH` if the
two builds disagree. `draw_digit.py` is the PC side: a tkinter canvas,
MNIST-style preprocessing (crop, scale to 20 px, center by mass in 28×28),
and pyserial.

`build_nan80.py verify` runs the image on `pyref.py` with six drawings (three
drawn shapes, blank, all-255, noise) and checks every reply and DISPLAY write
against an integer NumPy reference of the compiled model.
`make -C tb/fpga_top PROGRAM=nan80_draw` runs one drawing on the RTL.

**Results:**
- pyref: 6/6 match the reference.
- RTL (`tb/fpga_top`): digit 1, NPU 16,915 cycles, CPU-only 1,361,684.
- Real Basys 3: 6/6 match, with the same cycle counts as the RTL.
- **Speedup: 80.5×** (about 0.68 ms vs 54.5 ms at 25 MHz).

The CPU-only count equals pyref's instruction count, since the core is
single-cycle. pyref's NPU model finishes instantly, so its NPU counts
(about 975) aren't the benchmark; the RTL and board counts are.

## Key design decisions (area-specific — project-wide ones are in `prd.md` §3)

- **Develop against `pyref.py`'s simulated NPU, not real RTL.** This is
  the whole point of the parallel-tracks model — don't block compiler work
  on NPU hardware being ready; validate against the simulator (NAN-66)
  first, and only re-check against real silicon at the end (NAN-78).
- **Frontend stays narrow on purpose.** It only needs to parse the demo
  model's op set (matmul/conv, bias-add, a couple of activations) — not
  build a general ML-compiler frontend. `prd.md` §9's top risk #3 calls
  this out explicitly; resist widening it.
- **Emit LLVM IR, never patch `llc`.** NPU offload is expressed as ordinary
  volatile loads/stores to known addresses in the IR, lowered by the
  *stock* RV32I backend. If a codegen problem seems to need a backend
  patch, that's a sign the IR is wrong, not that `llc` needs changing.

## Key files

- `compiler/quantize/` — `model.py` (the demo model), `train.py` (trains
  it, `load_or_train_model()` is reused by `quantize.py`), `quantize.py`
  (post-training int8 export, NAN-71/72), `export/` (its committed output
  — small int8/int32 blobs + `metadata.json`, `prd.md` §8.3's format).
  `pytest compiler/quantize/` runs both test files.
- `compiler/frontend/` — `ir.py` (the `IRModule`/`OpIR`/`TensorIR`
  dataclasses) and `frontend.py` (`parse(export_dir) -> IRModule`,
  NAN-73). `test_frontend.py` covers the real committed export plus a
  synthetic one for every rejection path: `pytest compiler/frontend/`.
- `compiler/codegen/` — `codegen.py` (`emit_llvm_ir(module, mode=...) -> str`,
  NAN-74/75/76): LLVM IR emission, `compute_fixed_point_multiplier()` for
  integer-only requantization, `_emit_matmul_npu()` (NAN-76's register-poke
  lowering) and `MODE_CPU_ONLY`/`MODE_CPU_NPU` (the build flag, FR-17).
  `test_codegen.py` covers IR-validity (`opt`'s verifier, unmodified
  `llc -mtriple=riscv32` for both modes, skipped without LLVM on `PATH`),
  both modes' selection behavior, and — built on the shared
  `_validate_mode_against_pyref()` helper (NAN-77, FR-18) — full
  compile-link-run-through-pyref checks against `quantize.py`'s reference
  on real test images for both the CPU-only and NPU-offload paths, plus
  the explicit `test_fr18_gate_both_modes_validated_against_pyref_before_fpga`
  gate that runs both side by side (all skipped without a RISC-V
  toolchain): `pytest compiler/codegen/`.
- `software/linker.ld` + `software/startup.s` — must match
  `interface_spec.md` §8's address map exactly; edit both in the same
  commit if the memory map ever changes.
- `software/elf2mem.sh <elf> <out-prefix>` — the ELF→memory-image flow.
  Run it after linking to get `<out-prefix>.bin` (for `pyref.py`) and
  `<out-prefix>.hex` (for `data_mem.sv`).
- `software/model/pyref.py` — the RV32I + NPU-register reference
  interpreter. `pyref.run(image_bytes)` returns the register-write trace
  to diff against RTL sim. `software/model/test_pyref.py` covers every
  opcode, the NPU register block (the spec's worked example, a NumPy-style
  matmul check, every rejection case, and a real program driving it
  through actual store/load instructions), plus a real end-to-end
  compile-link-convert-interpret round trip (skipped if no RISC-V
  toolchain is on `PATH`): `pytest software/model/`.
- `software/programs/nan78_report.S` + `validate_compiled_fpga.py` (NAN-78)
  and `nan79_demo.S` + `run_digit_demo.py` (NAN-79) — the two
  compiler-to-FPGA scripts, see their own sections above. Both follow the
  same shape: a small hand-written driver that calls the compiled
  `infer()` and reports over UART, and a Python `prepare`/`check` tool
  that builds the image, confirms `pyref.py` agrees before anything is
  trusted, and later diffs a real UART capture against that reference.

## Gotchas

- **RISC-V small-data sections need explicit linker-script rules.** GCC
  puts small globals in `.sdata`/`.sbss` (gp-relative addressing), not
  `.data`/`.bss` — a linker script that only matches `.bss*` silently
  leaves `.sbss` unzeroed by `startup.s`'s loop. `linker.ld` folds
  `.sdata*` into `.data` and `.sbss*` into `.bss` so `_bss_start`/
  `_bss_end` actually cover everything that needs zeroing.
- **`objcopy -O verilog` defaults to 1 byte per line.** `data_mem.sv`
  models memory as `logic [31:0] mem [...]` (word-wide), so a byte-wide
  hex file won't `$readmemh` cleanly into it — `elf2mem.sh` passes
  `--verilog-data-width 4` to emit one word per line instead.
- **No `riscv32-unknown-elf-*` toolchain was available on this machine.**
  Used `riscv64-elf-gcc`/`riscv64-elf-binutils` (Homebrew) instead, which
  is multilib and produces identical RV32I output via
  `-march=rv32i -mabi=ilp32`. `elf2mem.sh` looks for either prefix.
  Whoever sets up `riscv32-unknown-elf-*` proper should confirm the same
  flow still works with it.
- **An "illegal" encoding is a silent NOP, not an exception.**
  `rtl/control.sv` drives every side-effect output low for an
  opcode/funct3/funct7 combination it doesn't recognize (reserved
  encodings, the M extension, SYSTEM/MISC-MEM) — `pyref.py` matches that
  exactly (pc+4, no register/memory write, no trace entry) rather than
  raising, so a test program with a stray illegal word behaves the same
  way in both places instead of pyref crashing where RTL would just skip it.
- **Zero-centering an activation before quantizing silently breaks the
  bias unless you fold the offset into it.** First pass at `quantize.py`
  centered the input image by `-0.5` (common practice) before quantizing
  it, which collapsed test accuracy from 93.6% to ~16%: `(x - 0.5) @ W` is
  not `x @ W` minus a per-tensor constant you can ignore — it's offset by
  `0.5 * W.sum(axis=0)`, which the already-quantized bias doesn't account
  for. Since MNIST pixels are already non-negative (same as the post-ReLU
  hidden activation), the fix was to just not center the input at all —
  quantize it as-is with `zero_point = 0`, consistent with the rest of
  the scheme. If a future activation genuinely needs centering, the bias
  must be adjusted by `offset * weight.sum(axis=0)` in the same pass.
- **`quantize.py`'s `op_graph` referenced activation tensors by names
  (`"input_q"`, `"hidden_q"`) that didn't exist anywhere in its own
  `tensors` table** (which used `"input"`/`"hidden"`). Building the
  frontend (NAN-73) — the first real consumer of this contract — is what
  caught it: `frontend.py` now validates that every `matmul`'s `input`
  resolves to an actual tensor, so a mismatch like this is a parse error,
  not a silent dangling reference. Fixed at the source in `quantize.py`;
  the committed `export/metadata.json` was regenerated.
- **Hand-written multi-block LLVM IR needs an explicit branch into every
  block, even "adjacent" ones.** Textual IR has no implicit fallthrough:
  two labels in a row with no terminator between them is invalid, and
  `codegen.py`'s first draft hit exactly that between every op's blocks.
  Fixed by having every `_emit_*` helper's returned text *start* with its
  own `br label %its_first_block` — that line becomes the previous
  block's terminator by simple string concatenation, so the caller never
  has to special-case "is this the first op" or guess a block name.
- **An MMIO poll loop needs `volatile` loads/stores, or `llc` can hoist the
  load and hang the loop.** `_emit_matmul_npu`'s poll reads `NPU_STATUS`
  every iteration with nothing else in the loop body writing to that
  address, which is exactly the shape of a loop-invariant load a backend
  is entitled to hoist out of the loop if it can prove nothing aliases it
  — `llc` doesn't need middle-end `opt` passes to do this, its own
  codegen pipeline can. Marking every NPU-register load/store `volatile`
  in the emitted IR is what tells it the memory is externally mutated
  (by real hardware, or by `pyref.py`'s simulated registers) and must not
  be folded, reordered past, or eliminated.
- **Bare `rv32i` (no M extension) doesn't mean `mul`/`i64` arithmetic is
  off the table — it means they become libcalls.** `llc -mtriple=riscv32`
  lowers an `i32 mul` to a tail call to `__mulsi3` and an `i64 mul` to
  `__muldi3` rather than inline instructions, which is exactly what "no M
  extension" is supposed to mean, not a sign the IR is wrong. Both are
  defined in the riscv32/ilp32 `libgcc.a` the toolchain already ships
  (`riscv64-elf-gcc -print-libgcc-file-name -march=rv32i -mabi=ilp32`), so
  linking it in (alongside `startup.s`, same as any other compiled
  program) is all a consumer of this codegen's output needs to do.
- **`tb/fpga_top` may not elaborate on every local Icarus Verilog
  install, regardless of which program is baked in.** On one machine with
  Icarus 13.0, `make -C tb/fpga_top PROGRAM=<anything>` (including the
  already-merged `hello` and `nan78` images, not just NAN-79's
  `nan79_demo`) fails at elaboration on `rtl/uart_rx.sv:62` ("this
  assignment requires an explicit cast") — a CPU-area RTL/toolchain-version
  issue, not something a compiler-area change can cause or fix. If this
  shows up, `pyref.py`'s software-model validation (NAN-77's gate, and
  `run_digit_demo.py prepare`'s own `pyref` check) is still a complete,
  independent check that the compiled binary itself is correct; only the
  RTL-level cross-check needs a working `tb/fpga_top` toolchain or the
  real board.
