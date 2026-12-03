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

It also passes the **official RISC-V RV32I architectural test suite**, 38/38
(NAN-58, `tb/arch_test`). Every test is checked two ways: its signature
must match the suite's official reference, and its register-write trace must
match `pyref.py`.

Main memory uses block-RAM (synchronous-read) timing (NAN-85), which is what
the Basys 3 can actually build. Everything above runs on that timing.

`fpga_top.sv` puts the core on the Basys 3 (NAN-60): it divides the
100 MHz oscillator to a 25 MHz CPU clock, synchronizes reset, and bakes the
program into block RAM. `tb/fpga_top` simulates that exact design printing
`hello.c` over UART at 115200 baud.

**On the real board (NAN-60, Vivado 2026.2):** main memory is 16 × RAMB36,
timing closes at 25 MHz (WNS +0.667 ns), and the design uses about 1.2k LUTs
(5.6%) and no DSPs. Programmed over USB-JTAG, the Basys 3 prints `hello.c`'s
111 bytes, identical to the simulation's expected output. `interface_spec.md`
§9 has the steps.

**7-segment display (NAN-80):** a DISPLAY register at `0x1000_3000`
(`[15:0]` four hex digits, `[19:16]` per-digit enables, written with `sw`)
drives `seg7.sv`, which scans the Basys 3's four common-anode digits
(active-low `seg`/`dp`/`an`) at about 190 Hz per digit from the 25 MHz
clock. With the NPU and display in, the build is about 8.2k LUTs and closes
25 MHz at WNS +0.049 ns, but only with the timing-driven directives in
`fpga/build.tcl` (Explore / ExtraTimingOpt / AggressiveExplore
`phys_opt_design`); default settings missed by 0.443 ns.

## Key design decisions (area-specific — project-wide ones are in `prd.md` §3)

- **Single-cycle, no pipeline, no hazards.** `regfile.sv` has no
  same-cycle write-then-read forwarding on purpose — decode always reads
  the state left by the *previous* instruction's writeback. Don't add a
  bypass mux; there's no hazard to fix in a single-cycle core.
- **One dual-port block RAM services both fetch and data, on opposite
  clock edges.** `data_mem.sv` gives the PC its own read port and the
  load/store path its own read/write port. Block-RAM reads are clocked, so
  a single-cycle core splits each clock:
  - **rising edge:** the fetch port latches `pc_fetch.pc_next`, so
    `instr_data` is the word at `pc` all cycle
  - **first half:** the ALU computes the address
  - **falling edge:** the data port reads or writes
  - **second half:** the load value settles before the regfile write

  This keeps one instruction per clock with no stall logic. The cost is that
  each *half* cycle must fit real logic, hence a ~25 MHz CPU clock. The RTL
  follows Vivado's byte-write TDP template so it maps to RAMB36.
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
  spinning on a jump-to-self, which the testbenches detect, so the sim needs
  no halt instruction. The official suite doesn't need `ecall` either:
  `tb/arch_test/model_test.h` halts with the same jump-to-self.
- **The NPU shares main memory, and the CPU always wins (NAN-69).**
  `mem_arbiter.sv` sits between the core and `data_mem`'s load/store port.
  A CPU load/store takes the port; in every other cycle a waiting NPU
  request gets it. The CPU can't stall (single-cycle, no stall logic) and
  the NPU's valid/ready port can wait, so this needs no fairness FSM. The CPU
  never runs slower because of the NPU. Rule table and test are in
  `interface_spec.md` §12.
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
- **Official suite: riscv-arch-test 2.7.4, two references per test.** 2.7.4
  is the last release that ships official reference signatures for RV32I.
  Newer ones need the Sail model to generate them. `tb/arch_test` compares
  each test's signature to that reference and its trace to `pyref`, so a
  failure lands on the exact instruction where the core and the model
  disagree. Making `sra` behave like `srl` on purpose failed `sra-01` on 35
  words, as it should.
- **The arch tests run with 4 MiB of memory, not 64 KiB.** The branch and
  jump tests pad their code to test far offsets (`jal-01` is 1.7 MB), so
  `tb/arch_test` builds the core with `MEM_DEPTH_WORDS` = 1M words and
  links at 4 MiB. The instructions behave the same at any memory size; the
  board build keeps 64 KiB.

## Key files

- `rtl/nanonpu_pkg.sv` — shared `alu_op_e`, opcode/funct3 constants, the
  MMIO address map. Every module imports this; it's the single place an
  encoding is allowed to live.
- `rtl/<module>.sv` + `tb/<module>/test_<module>.py` — one pair per task.
- `rtl/core.sv` + `tb/core/` — the integrated core. Run it with
  `SIM=icarus make all-programs` (or `PROGRAM=hello`). It builds the program
  first via `software/programs/Makefile`. The core test runs the UART at
  divisor 1 so printing is fast; `tb/mmio` covers the real 115200 timing.
  `tb/core/harness.py` holds the run loop, the per-cycle X/opcode checks and
  the `pyref` diff, shared with `tb/arch_test`.
- `rtl/mem_arbiter.sv` + `tb/mem_arbiter/` (unit) + `tb/arbitration/` — CPU/NPU
  sharing of main memory. `tb/arbitration` puts the real core and the real
  NPU in one wrapper (`arb_top.sv`) and runs `software/programs/bus_stress.S`
  against an NPU matmul.
- `tb/arch_test/` — the official RV32I suite. `bash fetch_suite.sh` once
  (sparse clone of riscv-arch-test 2.7.4 into a git-ignored folder), then
  `SIM=icarus make suite` for all 38, or `make ARCH_TEST=add-01` for one.
  `model_test.h` is our target definition (boot, halt, signature bounds), and
  `link.ld` places `.text.init` at `RESET_PC`.
- `software/programs/` — `rv32i_selftest.S`, `hello.c`, and the Makefile
  that turns them into `.hex` images.
- `rtl/fpga_top.sv` + `tb/fpga_top/` + `fpga/` — the board design and its
  build. `bash fpga/build.sh [program]` (Vivado) bakes
  `software/programs/build/<program>.hex` (default `hello`) into the bitstream;
  `vivado -mode batch -source fpga/program.tcl` loads it onto the board.
- `software/linker.ld`, `software/startup.s` — match `interface_spec.md`
  §8's address map exactly; if you change the memory map, update both in
  the same commit.

## Gotchas

- **Tie off `core`'s NPU port when there's no NPU.** `npu_mem_valid` and the
  other `npu_mem_*` inputs must be driven, for example to 0. Left unconnected
  they float to Z, the arbiter's grant goes X, and every load/store breaks.
  `tb/core/harness.py` ties them low when the core is the top level.
  `fpga_top` connects them to the NPU.
- **Sample the core in the second half of the cycle.** With block RAM, a
  load's value appears just *after* the falling edge. `tb/core/harness.py`
  waits for the falling edge plus 1 ns before reading `wb_data`; sampling
  exactly on the edge sees the previous load's data. Cycle counts didn't
  change with NAN-85 (still one instruction per clock): 586 for the
  self-test and 27,281 for `hello`.
- **`pc_next` must equal `RESET_PC` during reset.** The fetch port latches
  `pc_next` on every rising edge, including those in reset. That's how the
  first instruction is already in `instr_data` the moment reset releases.
  Keep at least one clock edge inside reset (every testbench does).
- **Check the build's `nanonpu:` line every time.** `fpga/build.tcl` prints
  `RAMB36=16`, meaning `data_mem` is in block RAM (the register file in LUT
  RAM is expected), and `WNS ≥ 0`, meaning timing closed. The first build had
  only +0.67 ns of slack at 25 MHz. The worst path gets only half a cycle
  (20 ns): from the instruction fetched on the rising edge, through decode,
  the register file and the address adder (22 logic levels), to the data
  port's write enable on the falling edge. With the NPU in (NAN-80) that
  path needs `build.tcl`'s timing-driven directives to close, and slack is
  down to +0.049 ns. If a later change makes WNS negative, the fix is a
  slower CPU clock (÷8 = 12.5 MHz keeps 50% duty), not pipelining.
- **Synth 8-6841 on `mem_reg` is expected.** Vivado doesn't use the RAMB36
  byte-write enables because each of the 16 RAMs holds a 2-bit slice of the
  word. A single write enable per RAM still lands in one byte lane, so byte
  and halfword stores are correct.
- **XDC files are not full Tcl.** Vivado skips `for` loops in a constraint
  file with only a critical warning (Designutils 20-1307). That left every
  LED unplaced and failed DRC UCIO-1 at `write_bitstream`. Write one
  `set_property` per pin.
- **The CPU clock is a ÷4 counter, not an MMCM.** It's a plain flop
  divider so the same RTL simulates in Icarus; Vivado puts it on a global
  buffer, and the XDC declares it as a generated clock. It must stay an
  even divide: the core uses both edges.
- **MMIO is decoded in `mmio.sv`, not in the core.** `mmio.hit` is the one
  place that knows which addresses are I/O. `core.sv` muxes `read_data` on
  it and blocks the `data_mem` write when it's set. The register map (§8) is
  word-aligned: TXDATA/STATUS/RXDATA at `0x1000_0000/4/8`, and the cycle
  counter lo/hi at `0x1000_1000/4`.
- **UART driver rule: poll `tx_busy` before every TXDATA write.** A write
  while busy is dropped silently. `rx_ready` rises mid stop bit, so a "byte
  arrived → echo it" loop that skips the poll loses bytes. The MMIO
  testbench hit exactly this in its loopback test.
- **The UART bit period is `round(CLK_FREQ_HZ / BAUD_RATE)` clocks, so
  keep `CLK_FREQ_HZ` honest.** `mmio` runs on the CPU clock, and
  `fpga_top` passes 25 MHz, giving 217 clocks per bit and +0.006% error.
  NAN-60 replaced the old "16 × divisor" formula, which gave −3.12% at
  25 MHz; the 16× bought nothing, because RX counts clocks rather than
  oversampling. Pass the wrong frequency and the baud rate is silently off.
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
- **cocotb 2: read 1-bit signals with `int(dut.x.value)`.** `.value.integer`
  no longer exists on 1-bit signals; `int()` works for every width
  (NAN-86 fixed `tb/alu`; NAN-52 did the same for `tb/control`).
- **cocotb 2 + Icarus drop writes made at simulation time 0.** A test that
  runs first and drives inputs immediately leaves them `Z`. In `tb/pc_fetch`
  that left `rst_n` floating and `pc` X. Wait 1 ns (`await Timer(1,
  unit="ns")`) before driving anything in a test that may run first
  (NAN-86).
- **The suite's `jalr` macro doesn't assemble with binutils ≥ 2.40.**
  `TEST_JALR_OP` uses `la x0, 5b`, which newer `as` rejects.
  `fetch_suite.sh` patches that one line to `auipc rd, 0; addi rd, rd, 0`:
  the same value in the same two instructions, so the layout and signatures
  are unchanged, and the official reference still checks them. If you
  re-fetch the suite by hand, run the script so the patch is applied.
- **`make` targets in `tb/arch_test` are absolute paths.** To build one
  image by hand, use `make $PWD/build/<test>.hex`, not `build/<test>.hex`.
