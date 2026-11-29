# compiler/

The from-scratch compiler and its quantization export script — Sharib's
area (`docs/prd.md` §12).

- `quantize/` — the PyTorch int8 post-training quantization + export script
  ([NAN-71](https://sharibmasum.atlassian.net/browse/NAN-71),
  [NAN-72](https://sharibmasum.atlassian.net/browse/NAN-72)). Pure laptop
  work; nothing here waits on CPU or NPU hardware.
- `frontend/` — parses the exported model's op graph into the compiler's
  internal IR ([NAN-73](https://sharibmasum.atlassian.net/browse/NAN-73)).
  Deliberately narrow (`docs/prd.md` §9, top risk #3) — it only needs to
  understand the demo model's op set, not be a general ML-compiler frontend.
- `codegen/` — LLVM IR emission, the CPU-only fallback path, and NPU-offload
  codegen that targets the same memory-mapped register protocol as the
  hand-written NPU driver ([NAN-74](https://sharibmasum.atlassian.net/browse/NAN-74),
  [NAN-75](https://sharibmasum.atlassian.net/browse/NAN-75),
  [NAN-76](https://sharibmasum.atlassian.net/browse/NAN-76)).

**Status:** scaffolding only. The quantization/frontend/LLVM-IR work
(`quantize/`, `frontend/`, the non-NPU half of `codegen/`) can start any
time — none of it needs CPU or NPU hardware. The NPU-offload half of
`codegen/` additionally needs the NPU register contract locked
([NAN-64](https://sharibmasum.atlassian.net/browse/NAN-64)) — see
`docs/prd.md` §7.2, gate G1. See `docs/jira.md` for the Compiler epic's full
ticket list.
