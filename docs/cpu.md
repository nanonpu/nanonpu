# CPU core

Owner: Sarvesh. Covers `rtl/`, `tb/<cpu-module>/`, `fpga/`, `software/`.
Binding port/timing contract: [`interface_spec.md`](interface_spec.md) —
this doc is the narrative "how it works and why," not the spec itself.

## What's built right now

All ten CPU-phase tasks have RTL and a passing standalone cocotb testbench:
ALU, register file, decoder, control unit, PC/fetch, branch unit, data
memory, and MMIO (UART + cycle counter). None of that is wired together
yet — there is no integrated core, no architectural-test-suite run, and
nothing has touched an FPGA. `fpga/build.sh` and `constraints.xdc` exist but
target only a standalone blink/UART-echo test, not the CPU.

Next up (see `docs/jira.md`, NAN-57 onward): wire the ten modules into one
single-cycle datapath, pass the official RV32I architectural tests, then
bring the result up on a real board.

## Key design decisions (area-specific — project-wide ones are in `prd.md` §3)

- **Single-cycle, no pipeline, no hazards.** `regfile.sv` has no
  same-cycle write-then-read forwarding on purpose — decode always reads
  the state left by the *previous* instruction's writeback. Don't add a
  bypass mux; there's no hazard to fix in a single-cycle core.
- **One dual-port memory services both fetch and data.** `data_mem.sv`
  gives the PC its own read port and the load/store path its own
  read/write port, both combinational reads, synchronous write. This is
  the simplest model that works for a single-cycle core, but real FPGA
  BRAM is usually synchronous-read — see Gotchas.
- **Control is a table, not hand-derived logic.** `control.sv` is one row
  per RV32I instruction; if you're adding an instruction, add a row, don't
  special-case it elsewhere.

## Key files

- `rtl/nanonpu_pkg.sv` — shared `alu_op_e`, opcode/funct3 constants, the
  MMIO address map. Every module imports this; it's the single place an
  encoding is allowed to live.
- `rtl/<module>.sv` + `tb/<module>/test_<module>.py` — one pair per task.
- `software/linker.ld`, `software/startup.s` — match `interface_spec.md`
  §8's address map exactly; if you change the memory map, update both in
  the same commit.

## Gotchas

- **BRAM sync-read risk (unsolved, tracked):** `interface_spec.md` §7 flags
  that FPGA block RAM is usually synchronous-read, which conflicts with
  the combinational-read model above. The fix, if needed at integration,
  is a half-cycle registered address or a 2-phase clock — not a redesign
  of the port list. Still open as of this writing; update this line with
  what actually happens once NAN-60/NAN-63 hit it.
- The ten modules were built and tested independently — the first time
  they'll actually run together is NAN-57 (integration). Don't assume a
  passing standalone testbench means zero integration surprises.
