# Compiler & toolchain

Owner: Sharib. Covers `compiler/` (`quantize/`, `frontend/`, `codegen/`)
and the toolchain-adjacent parts of `software/` (`linker.ld`, `startup.s`,
`elf2mem.sh`, `model/pyref.py`'s NPU-register simulator).

## What's built right now

`compiler/quantize/`, `compiler/frontend/`, and `compiler/codegen/` are
still empty scaffolding. `software/model/pyref.py` exists as an RV32I
interpreter (CPU-phase work, NAN-62) but doesn't yet simulate the NPU
register interface (that's NAN-66, blocked only on NAN-64) — it's also
still a stub for the RV32I interpreter itself (no fetch/decode/execute
loop yet).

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
quantization (NAN-71/72) and the frontend/LLVM-IR path (NAN-73/74/75) can
start the moment PyTorch + LLVM are installed locally. Only the
NPU-offload half of codegen (NAN-76) needs the register contract (NAN-64)
first, and only the very last validation (NAN-78) needs real NPU silicon.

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

- `compiler/quantize/` — PyTorch int8 post-training quantization + export
  script (NAN-71/72). Output format: `prd.md` §8.3.
- `compiler/frontend/` — parses the exported model into the compiler's
  internal IR (NAN-73).
- `compiler/codegen/` — LLVM IR emission (NAN-74), the CPU-only fallback
  path (NAN-75), and NPU-offload codegen (NAN-76).
- `software/linker.ld` + `software/startup.s` — must match
  `interface_spec.md` §8's address map exactly; edit both in the same
  commit if the memory map ever changes.
- `software/elf2mem.sh <elf> <out-prefix>` — the ELF→memory-image flow.
  Run it after linking to get `<out-prefix>.bin` (for `pyref.py`) and
  `<out-prefix>.hex` (for `data_mem.sv`).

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
