# Compiler & toolchain

Owner: Sharib. Covers `compiler/` (`quantize/`, `frontend/`, `codegen/`)
and the toolchain-adjacent parts of `software/` (`model/pyref.py`'s
NPU-register simulator).

## What's built right now

Nothing yet — `compiler/quantize/`, `compiler/frontend/`, and
`compiler/codegen/` are empty scaffolding. `software/model/pyref.py` exists
as an RV32I interpreter (CPU-phase work, NAN-62) but doesn't yet simulate
the NPU register interface (that's NAN-66, blocked only on NAN-64).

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

## Gotchas

- None yet — fills in as NAN-71 onward actually produce code. The first
  real one is likely to show up around NAN-76 (keeping the register
  sequence in lock-step with NAN-64's contract); write it down the day it
  bites, not at phase close-out.
