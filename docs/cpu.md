# CPU core

Owner: Sarvesh. Covers `rtl/`, `tb/<cpu-module>/`, `fpga/`, `software/`.
Binding port/timing contract: [`interface_spec.md`](interface_spec.md) —
this doc is the narrative "how it works and why," not the spec itself.

## What's built right now

All ten CPU modules (ALU, register file, decoder, control unit, PC/fetch,
branch unit, data memory, MMIO with UART + cycle counter) have RTL and a
standalone cocotb testbench. `rtl/core.sv` wires them into one single-cycle
RV32I core (NAN-57). In simulation it runs two real programs loaded through
the ELF → `$readmemh` flow, with no X anywhere:
- `rv32i_selftest.S` covers every RV32I instruction, checked against Python.
- `hello.c` is GCC-compiled C through `startup.s` and libgcc, printing over
  the UART.

Not done yet:
- the official architectural test suite (NAN-58, waits on `pyref.py`, NAN-62)
- block-RAM memory timing (NAN-85)
- running the core on the board (NAN-60). `fpga_top.sv` is still the
  standalone blink/UART-echo test.

## Key design decisions (area-specific — project-wide ones are in `prd.md` §3)

- **Single-cycle, no pipeline, no hazards.** `regfile.sv` has no
  same-cycle write-then-read forwarding on purpose — decode always reads
  the state left by the *previous* instruction's writeback. Don't add a
  bypass mux; there's no hazard to fix in a single-cycle core.
- **One dual-port memory services both fetch and data.** `data_mem.sv`
  gives the PC its own read port and the load/store path its own
  read/write port. Today both reads are combinational and writes are
  synchronous. That can't be built on our board, so it is changing; see
  Gotchas.
- **Target board: Digilent Basys 3 (Artix-7 XC7A35T), Vivado.** It has 100 MHz
  oscillator, 16 LEDs, and USB-UART on the programming cable. Resource
  check is in `interface_spec.md` §9.
- **Control is a table, not hand-derived logic.** `control.sv` is one row
  per RV32I instruction (the table is in `interface_spec.md` §4). If you're
  adding an instruction, add a row, don't special-case it elsewhere.
  `tb/control` keeps its own copy of the table and sweeps all 2^17
  opcode/funct3/funct7 combinations against it.
- **Illegal encodings are inert.** Unknown opcodes, reserved funct3 and
  undefined funct7 (e.g. M-extension `mul`) drive every control output low,
  so they write no register or memory and don't touch the PC. `control.sv`
  does this with one `legal` flag that resets everything at the end, not
  per-case cleanup, which was easy to get half right. `fence` falls out as a
  no-op the same way. `ecall`/`ebreak` are also inert. Test programs end by
  spinning on a jump-to-self, which `tb/core` detects, so the sim needs no
  halt instruction. NAN-58 revisits this if the official suite needs
  `ecall`.
- **The core adds glue, not new modules.** Everything the module contracts
  don't cover lives in `core.sv` as a few muxes decoded from `opcode`, not
  as new control ports. That covers operand A for `lui`/`auipc`, the
  `pc_plus4` writeback for jumps, the `is_jal`/`is_jalr` split, and the
  MMIO-vs-memory select on `mmio.hit`. The full table is in
  `interface_spec.md` §11.
- **Defined power-up state.** `regfile` starts all-zero and `data_mem` starts
  all-zero before `INIT_FILE` loads, matching the FPGA. Otherwise C code that
  saves an unwritten callee-saved register puts X on the bus. `tb/core`
  fails on any X in `pc`, the fetched instruction or a writeback.
- **The core tests are checked against Python, not self-graded.**
  `rv32i_selftest` stores results to a signature area that the testbench
  recomputes. A self-checking program with a broken `bne` would "pass" every
  check. Breaking `auipc` or the jump link value on purpose made `tb/core`
  fail, as it should.
- **Bit-exact against `pyref.py` (NFR-04).** `tb/core` also runs each
  program through `pyref.step()` and requires the core's `(pc, rd, value)`
  register-write trace and UART bytes to match exactly: 171 writes for the
  self-test, 7,813 for `hello`. `pyref`'s UART is infinitely fast, so the
  one thing excluded is the core's extra "wait while `tx_busy`" loop
  iterations, identified by a UART STATUS load that saw busy = 1. Cycle-counter
  reads match too: both count one per instruction from reset.

## Key files

- `rtl/nanonpu_pkg.sv` — shared `alu_op_e`, opcode/funct3 constants, the
  MMIO address map. Every module imports this; it's the single place an
  encoding is allowed to live.
- `rtl/<module>.sv` + `tb/<module>/test_<module>.py` — one pair per task.
- `rtl/core.sv` + `tb/core/` — the integrated core. Run it with
  `SIM=icarus make all-programs` (or `PROGRAM=hello`). It builds the program
  first via `software/programs/Makefile`. The core test runs the UART at
  divisor 1 so printing is fast; `tb/mmio` covers the real 115200 timing.
- `software/programs/` — `rv32i_selftest.S`, `hello.c`, and the Makefile
  that turns them into `.hex` images.
- `software/linker.ld`, `software/startup.s` — match `interface_spec.md`
  §8's address map exactly; if you change the memory map, update both in
  the same commit.

## Gotchas

- **BRAM sync-read: confirmed, fix planned (NAN-85).** 64 KiB doesn't fit
  in the Basys 3's ~50 KiB of LUT RAM, so main memory must be block RAM,
  which is synchronous-read. The fix is memory Plan B (`interface_spec.md`
  §7). Fetch latches `pc_fetch.pc_next` on the rising edge, so `instr_data`
  is valid all cycle. The data port latches `addr` on the falling edge, so
  `read_data` is valid in the second half before the regfile write. The CPU
  clock drops to ~25 MHz so each half-cycle fits the logic. The port list
  is unchanged, apart from the new `pc_next`. Until NAN-85 lands, the RTL
  still has the old combinational model.
- **MMIO is decoded in `mmio.sv`, not in the core.** `mmio.hit` is the one
  place that knows which addresses are I/O. `core.sv` muxes `read_data` on
  it and blocks the `data_mem` write when it's set. The register map (§8) is
  word-aligned: TXDATA/STATUS/RXDATA at `0x1000_0000/4/8`, and the cycle
  counter lo/hi at `0x1000_1000/4`.
- **UART driver rule: poll `tx_busy` before every TXDATA write.** A write
  while busy is dropped silently. `rx_ready` rises mid stop bit, so a "byte
  arrived → echo it" loop that skips the poll loses bytes. The MMIO
  testbench hit exactly this in its loopback test. The UART's bit period
  is 16 × the §8 divisor (864 clocks at 100 MHz/115200), shared by
  `uart_tx.sv` and `uart_rx.sv`.
- **Sims run in WSL, with Icarus.** Windows has no `make`/`iverilog`. The
  WSL Ubuntu has both, plus cocotb in `~/.cache/rvcourse-venv`. Its
  Verilator (5.020) is too old for cocotb 2 (needs ≥ 5.036), so use
  `SIM=icarus make` until it's upgraded. The WSL RISC-V compiler is
  `riscv64-unknown-elf-gcc`, which is multilib, so `-march=rv32i
  -mabi=ilp32` works.
- **Shell scripts need LF line endings.** With `core.autocrlf=true`, a
  Windows checkout gave `*.sh` CRLF endings and bash couldn't run them.
  `.gitattributes` now forces `*.sh` to LF.
- **Pass file paths as untyped `parameter`s.** Icarus can't pass a
  `parameter string` down the hierarchy (`Unable to bind variable`).
  `core.MEM_INIT_FILE` and `data_mem.INIT_FILE` are untyped for that
  reason; don't "fix" them to `string`.
- **`alu` and `pc_fetch` testbenches fail under cocotb 2 on main** (not
  integration bugs, both RTL work in `tb/core`). The ALU test uses the
  removed `.value.integer` on a 1-bit signal. One pc_fetch test reads `pc`
  while it's X during a reset re-assert. Tracked in NAN-86.
