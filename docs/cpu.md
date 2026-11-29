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
  no-op the same way. `ecall`/`ebreak` are also inert for now; NAN-57/58
  decide whether they need to halt the sim.

## Key files

- `rtl/nanonpu_pkg.sv` — shared `alu_op_e`, opcode/funct3 constants, the
  MMIO address map. Every module imports this; it's the single place an
  encoding is allowed to live.
- `rtl/<module>.sv` + `tb/<module>/test_<module>.py` — one pair per task.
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
- **Control's ports don't cover operand A or the writeback source.**
  `lui` needs ALU operand A = 0, `auipc` needs A = `pc`, and `jal`/`jalr`
  write `pc_plus4`. None of that is a control output in §4. NAN-57 has to
  derive them from `opcode` (or add the ports and update §4). The details
  are under the §4 table.
- **MMIO is decoded in `mmio.sv`, not in the core.** `mmio.hit` is the one
  place that knows which addresses are I/O. NAN-57 muxes `read_data` on it
  and blocks the `data_mem` write when it's set. The register map (§8) is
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
  `SIM=icarus make` until it's upgraded.
- The ten modules were built and tested independently — the first time
  they'll actually run together is NAN-57 (integration). Don't assume a
  passing standalone testbench means zero integration surprises.
