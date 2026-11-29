# NPU

Owner: Shorya. Covers `npu/`, `tb/npu/`. Binding register-interface
contract once locked: [`interface_spec.md`](interface_spec.md) §8 (NAN-64)
— this doc is the narrative "how it works and why," not the contract
itself.

## What's built right now

Nothing yet — `npu/rtl/` and `tb/npu/` are empty scaffolding. The register
interface contract (NAN-64) hasn't locked, so there's nothing for RTL to
implement against. The draft shape is in `prd.md` §7.3.

This is expected, not behind schedule: per `prd.md` §7.2's parallel-tracks
model, NPU RTL work starts the day the register contract locks (gate G1),
independent of whether the CPU phase has closed.

## Key design decisions (area-specific — project-wide ones are in `prd.md` §3)

- **Memory-mapped registers only, no custom RISC-V opcode.** This is
  locked project-wide (`prd.md` §3) specifically so the compiler's stock
  `llc` backend never needs patching — don't propose a custom instruction
  as a shortcut, even if it'd be faster to design.
- **No NPU-local memory.** The NPU reads/writes the CPU's shared main
  memory through the same address space. There's no DMA engine and no
  second memory to design — but that means bus arbitration with the CPU
  (NAN-69) is a real correctness risk, not a formality.
- **8 × 8 MAC array (NAN-65).** The 64 units budget 64 of the Basys 3's
  90 DSP slices. The array processes output matrices in tiles. A single-image
  inference only uses one row of the array. See [the sizing decision](interface_spec.md#npu-array-sizing)
  for the budget and workload tradeoff.

## Key files

- `npu/rtl/` — the MAC/systolic array, once NAN-64/NAN-65 land.
- `tb/npu/` — its cocotb testbench, validated first against
  `software/model/pyref.py`'s NPU-register simulator (NAN-66), then against
  real RTL.

## Gotchas

- None yet — this section fills in as NAN-64 onward actually produce code.
  Don't leave it empty once there's something to say; a gotcha found during
  NAN-67/68 belongs here the same day it's found, not at phase close-out.
