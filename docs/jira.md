# jira.md: Ticket brief for the Jira agent

Companion to **docs/prd.md**. `prd.md` is the source of truth for *what* we
build (§5's FR-xx are the actual requirements). This file is *who does what,
how it's broken into tickets, and how to set up* — and it's also the
human-readable mirror of the live board: [Jira project `NAN`, sprint **THE
SPRINT**](https://sharibmasum.atlassian.net/jira/software/projects/NAN/boards/36).

**Keep this in sync with Jira**, and with `docs/prd.md` §5's FR numbers —
every ticket below traces back to one. If you split, reassign, or re-scope a
ticket in Jira, reflect it here in the same PR, and vice versa.

---

## 0. Instructions for the Jira agent

1. **Connect.** Use the Atlassian connector, site `sharibmasum.atlassian.net`
   (cloudId `4490dde8-dc85-476f-a7ed-9fd95409134d`), project **`NAN`**. If
   `NAN` doesn't exist or you can't write to it, stop and ask the human.
   Don't create a project.
2. **Find the people.** Account IDs as of this doc (re-resolve by display
   name via `listJiraIssueAssignableUsers`/`getPeopleInfo` if any of these
   stop resolving — don't guess):

   | Person | Jira display name | Account ID |
   |---|---|---|
   | Sarvesh | Sarvesh Mohan | `712020:f27366c0-643d-4a8e-ada8-969eae4fa4da` |
   | Shorya | Shoryapahuja26 | `712020:bd366a9c-e684-4ee8-8b45-15fdac41ff4c` |
   | Sharib | Sharib Masum | `712020:4346ca31-2a3f-4986-a734-b34356f33a63` |

3. **Avoid duplicates.** Before creating any issue, search
   `project = NAN AND summary ~ "<key phrase>"`. If it exists, skip it and
   record the existing key.
4. **Create epics first** (§3), then every ticket in §5 as a **Task** whose
   `parent` is its epic.
   - Summary: exactly the title in §5 (no ref prefix — this project's
     tickets are referenced by Jira key, e.g. `NAN-67`, not a custom ref).
   - Assignee: the ticket's owner (§5), by account ID.
   - Priority: P0 → Highest, P1 → High, P2 → Medium, P3 → Low.
   - Labels: the area label(s) (`area-cpu`, `area-npu`, `area-compiler`,
     `area-tool`, `area-sys`, `area-demo`) and any `gate-G#` listed in §4.
   - Size, if useful context (not a Jira field here — no Story Points field
     is configured on this project; §5's Size column is informal t-shirt
     sizing for planning, S/M/L).
   - Description: requirement + **Acceptance criteria** checklist, per §5.
5. **Link dependencies.** After every issue exists, add a **`Blocks`** link
   (inward = blocker, outward = blocked) for each pair in a ticket's
   *Blocked by* list — see §5 and the restated graph in §7. *Soft
   dependencies* (noted inline, not in *Blocked by*) go in the description
   only; don't link them.
6. **Everything lands in sprint "THE SPRINT"** (sprint ID `50`) except the
   one P3 backlog item (§5, NAN-84), which stays in the backlog. Don't
   create a new sprint.
7. **Report back.** Finish with a table of ticket → Jira key → assignee,
   plus any failures.

**Current sync state (as of this doc's last edit):** all 41 issues (4 epics
+ 37 tasks) exist in Jira with the summary, assignee, area label, and
description's requirement text below. **Priority and `gate-G#` labels in §5
are the intended values and are not yet pushed to live Jira** — every issue
currently sits at the Jira default (Medium, or Low for NAN-84) with only its
area label(s) set. The **Acceptance criteria** checklists below are also
not yet in the live descriptions. Push either if asked; until then, treat
this file as the fuller version and Jira as the leaner one.

---

## 1. Team and areas

| Person | Area | Area label(s) | Living doc |
|---|---|---|---|
| **Sarvesh** | CPU core: RTL, integration, FPGA bring-up, board selection (`rtl/`) | `area-cpu`, `area-sys` | [`docs/cpu.md`](cpu.md) |
| **Shorya** | NPU: RTL, register interface, driver, FPGA integration (`npu/`) | `area-npu` | [`docs/npu.md`](npu.md) |
| **Sharib** | Compiler & toolchain: quantization, frontend, codegen, `pyref.py`, demo (`compiler/`, `software/`) | `area-compiler`, `area-tool` | [`docs/compiler.md`](compiler.md) |

Update your area's doc in the same commit as any ticket that touches it —
not at phase close-out (`docs/prd.md` §14, NFR-09).

Full ownership rationale (including each person's secondary tickets outside
their primary area) is `docs/prd.md` §12.

---

## 2. Setup guide

Lighter than a typical project's setup guide — this one needs no cloud
accounts and no paid APIs (`docs/prd.md` §10). The board is a Digilent
Basys 3 (NAN-48), so the FPGA toolchain is AMD Vivado.

### 2.1 Accounts

None required to start. Hardware bring-up needs a free AMD account to
download **Vivado ML Standard**. The free edition covers the Basys 3's
XC7A35T, so no license file is needed (and never commit one).

### 2.2 Local machine (everyone)

- RTL simulator: **Verilator** or **Icarus Verilog**.
- **cocotb** (`pip install cocotb`) — every testbench under `tb/` uses it.
- **GTKWave** for waveform debugging.
- A prebuilt **`riscv32-unknown-elf` GCC toolchain** (assembler/linker for
  every phase; also the P0/P1 C-program compiler before our own compiler
  exists).
- Python 3.11+.
- A USB-serial adapter and a terminal program (`screen`, `minicom`, PuTTY)
  for reading UART output once hardware is up.

### 2.3 Sharib — additionally, for compiler work

- **LLVM**, with `llc -mtriple=riscv32` available (stock RV32I backend —
  never patched; see `docs/prd.md` §3).
- **PyTorch** (`pip install torch`) for the quantization script and for
  loading/training the demo model.

Nothing above is gated on hardware existing — `compiler/quantize/` and
`compiler/frontend/` can start the moment this is installed (`docs/prd.md`
§7.2).

### 2.4 Sarvesh, Shorya — additionally, for hardware bring-up

- **Vivado ML Standard** (free) with Digilent's Basys 3 board files.
- Physical access to the Basys 3. A single micro-USB cable handles
  programming, power and UART, so you don't need a separate USB-serial
  adapter.

### 2.5 Read before building

- **Everyone:** `docs/prd.md` in full, then `docs/interface_spec.md` for
  whichever module you're building.
- **Compiler work (Sharib):** additionally `docs/prd.md` §7.3 (the NPU
  register contract draft) and §8.3 (the quantized model export format)
  before touching `compiler/`.

### 2.6 Note on git

This repo isn't a git repository yet. Once it is (and pushed to a GitHub
remote), the branching convention in `CLAUDE.md` applies: one branch per
ticket, named with the Jira key (e.g. `NAN-67-npu-mac-array`).

---

## 3. Epics

| Epic | Jira key | Owner | Description |
|---|---|---|---|
| **CPU Core (P0)** | [NAN-44](https://sharibmasum.atlassian.net/browse/NAN-44) | Sarvesh | Single-cycle RV32I core, built module by module, integrated, and brought up on the FPGA with UART output. Maps to `docs/prd.md` §7.2's "CPU" track. |
| **NPU (P1)** | [NAN-45](https://sharibmasum.atlassian.net/browse/NAN-45) | Shorya | The MAC/systolic-array accelerator and its memory-mapped register interface, hand-driven and validated. Maps to the "NPU" track. |
| **Compiler & Toolchain (P2)** | [NAN-46](https://sharibmasum.atlassian.net/browse/NAN-46) | Sharib | Quantization export, frontend, LLVM IR, NPU-offload codegen, CPU-only fallback. Maps to the "Compiler" track. |
| **Demo & Docs** | [NAN-47](https://sharibmasum.atlassian.net/browse/NAN-47) | shared | The end-to-end demo, the cycle-count benchmark, and keeping `README.md`/`docs/prd.md`/`docs/interface_spec.md`/`docs/jira.md` in sync at each phase close-out. |

Tickets under each epic: see §5, grouped the same way.

---

## 4. Gates

Gates are the only real ordering constraint in this backlog (`docs/prd.md`
§7.2) — everything else runs in the parallel design/software track. A gate
passes when every ticket it lists is Done.

| Label | Pass condition | Closed by |
|---|---|---|
| `gate-G0` | FPGA board picked | NAN-48 |
| `gate-G1` | NPU register interface locked into `docs/interface_spec.md` §8 | NAN-64 |
| `gate-G2` | Integrated CPU core passes architectural tests *and* is up on the FPGA over UART | NAN-58 + NAN-60 |
| `gate-G3` | NPU RTL simulated and validated, *and* on the real board | NAN-67/68 + NAN-70 |
| `gate-G4` | Compiler's NPU-offload binary re-validated against real NPU silicon | NAN-78 |

---

## 5. Tickets

Folder paths below reflect the actual repo structure: `rtl/` + `tb/<module>/`
for the ten CPU modules (Sarvesh's area), `npu/rtl/` + `tb/npu/` for the NPU
(Shorya's), `compiler/{quantize,frontend,codegen}/` for the compiler
(Sharib's), `software/{model,programs}/` for shared toolchain/test-program
code. See `docs/prd.md` §13 for the full table.

### EP-CPU · CPU Core — [NAN-44](https://sharibmasum.atlassian.net/browse/NAN-44)

#### NAN-48 · Pick target FPGA board (DSP/BRAM budget check)
- **Owner:** Sarvesh · **P0** (Highest) · Size S · Labels: `area-sys`, `gate-G0` · Blocked by: none · **Status: In Progress** · PRD §3, §9
- Choose the board. Check DSP-slice count against the planned NPU array size and BRAM/SRAM against the 64 KiB main-memory map before committing.
- **Result:** Digilent Basys 3 (Artix-7 XC7A35T), Vivado. 90 DSPs, enough for an 8×8 int8 array (64). 50 × 36 Kb block RAM, with 64 KiB using about 32%. LUT RAM (~50 KiB) can't hold 64 KiB, so memory Plan B is required. That rework is spun out as NAN-85.
- **Acceptance:**
  - [x] Board chosen and named in `docs/interface_spec.md` §9
  - [x] DSP-slice count checked against a sketched NPU array size
  - [x] BRAM/SRAM checked against the 64 KiB main-memory map

#### NAN-49 · ALU: implement & verify RTL
- **Owner:** Sarvesh · **P0** (Highest) · Size S · Labels: `area-cpu` · Blocked by: none · **Status: Done** · PRD §5 FR-01, interface_spec §1
- `rtl/alu.sv` + `tb/alu/`. Combinational, `alu_op_e`-selected.
- **Acceptance:**
  - [x] RTL implements all `alu_op_e` operations
  - [x] cocotb testbench covers edge cases + randoms vs. the Python model

#### NAN-50 · Register file: implement & verify RTL
- **Owner:** Sarvesh · **P0** (Highest) · Size S · Labels: `area-cpu` · Blocked by: none · **Status: Done** · PRD §5 FR-01, interface_spec §2
- `rtl/regfile.sv` + `tb/regfile/`. Async reads, synchronous write, x0 hardwired zero, no same-cycle write-then-read forwarding.
- **Acceptance:**
  - [x] x0 hardwired zero
  - [x] No same-cycle write-then-read forwarding, verified by the testbench

#### NAN-51 · Decoder/immediate generator: implement & verify RTL
- **Owner:** Sharib (secondary) · **P0** (Highest) · Size M · Labels: `area-cpu` · Blocked by: none · **Status: Done** · PRD §5 FR-01, interface_spec §3
- `rtl/decoder.sv` + `tb/decoder/`. All six `instr_fmt_e` formats.
- **Acceptance:**
  - [x] All six formats (R/I/S/B/U/J) decode correctly
  - [x] Immediate sign-extension verified for I/S/B/U/J

#### NAN-52 · Control unit: implement & verify RTL
- **Owner:** Sarvesh · **P0** (Highest) · Size M · Labels: `area-cpu` · Blocked by: none · **Status: Done** · PRD §5 FR-01, interface_spec §4
- `rtl/control.sv` + `tb/control/`. One row per RV32I instruction.
- **Acceptance:**
  - [x] Every opcode/funct3/funct7 combination produces the correct control signals
  - [x] Table matches `interface_spec.md` §4 exactly

#### NAN-53 · PC / instruction fetch: implement & verify RTL
- **Owner:** Sharib (reassigned from Sarvesh) · **P0** (Highest) · Size S · Labels: `area-cpu` · Blocked by: none · **Status: Done** · PRD §5 FR-01, interface_spec §5
- `rtl/pc_fetch.sv` + `tb/pc_fetch/`. Priority jump > branch > pc+4.
- **Acceptance:**
  - [x] Priority `jump_taken` > `branch_taken` > `pc+4` verified
  - [x] Resets to `RESET_PC`

#### NAN-54 · Branch unit: implement & verify RTL
- **Owner:** Sharib (secondary) · **P0** (Highest) · Size M · Labels: `area-cpu` · Blocked by: none · **Status: Done** · PRD §5 FR-01, interface_spec §6
- `rtl/branch_unit.sv` + `tb/branch_unit/`.
- **Acceptance:**
  - [x] All six branch conditions verified
  - [x] `jal`/`jalr` target computation matches spec

#### NAN-55 · Data memory / load-store unit: implement & verify RTL
- **Owner:** Sharib (reassigned from Sarvesh) · **P0** (Highest) · Size M · Labels: `area-cpu` · Blocked by: none · **Status: Done** · PRD §5 FR-01, interface_spec §7
- `rtl/data_mem.sv` + `tb/data_mem/`. Dual-port, both reads combinational, write synchronous. The module NAN-69 later arbitrates with the NPU.
- **Acceptance:**
  - [x] Dual-port (fetch + data) behavior verified
  - [x] Both reads combinational, write synchronous, byte enables correct

#### NAN-56 · Memory-mapped I/O (UART + cycle counter): implement & verify RTL
- **Owner:** Sarvesh (reassigned from Shorya) · **P0** (Highest) · Size M · Labels: `area-cpu` · Blocked by: none · **Status: Done** · PRD §5 FR-01/FR-04, interface_spec §8
- `rtl/mmio.sv`, `rtl/uart_tx.sv`, `rtl/uart_rx.sv` + `tb/mmio/`. Shorya still extends it with the NPU register block later (NAN-70). The register map is in interface_spec §8.
- **Acceptance:**
  - [x] UART 8N1 byte-at-a-time tx/rx verified
  - [x] Cycle counter free-running, correct 64-bit increment

#### NAN-57 · Integrate ten modules into one single-cycle core
- **Owner:** Sarvesh · **P0** (Highest) · Size L · Labels: `area-cpu` · Blocked by: NAN-49..56 (all ten modules) · Blocks: NAN-58 · **Status: Done** · PRD §5 FR-02
- Wire all ten modules into one single-cycle datapath; add any RV32I instruction the per-module testbenches didn't already force into existence.
- **Result:** `rtl/core.sv` + `tb/core/`. Runs `software/programs/rv32i_selftest.S` (every RV32I instruction, signature checked against Python) and `hello.c` (GCC C over the UART) with no X. Both match `pyref.py`'s register-write trace and UART output bit-exactly. Wiring in `interface_spec.md` §11.
- **Acceptance:**
  - [x] All ten modules wired into one single-cycle core
  - [x] Any RV32I instruction missing from individual testbenches is added
  - [x] Core boots and runs a hand-written program in simulation

#### NAN-58 · Pass official RISC-V RV32I architectural test suite in simulation
- **Owner:** Sarvesh · **P0** (Highest) · Size L · Labels: `area-cpu`, `gate-G2` · Blocked by: NAN-57, NAN-62 · Blocks: NAN-60 · **Status: Done** · PRD §5 FR-02, NFR-01
- Run the integrated core against the official suite until fully green.
- **Result:** `tb/arch_test/` runs riscv-arch-test 2.7.4's 38 RV32I tests on `rtl/core.sv`: **38/38 pass**. Each test's signature matches the official reference, its register-write trace matches `pyref.py` exactly, and there's no X. The 8 initial failures were the branch/jump tests not fitting in 64 KiB (they pad to test far offsets), fixed by simulating with 4 MiB. There were no core bugs.
- **Acceptance:**
  - [x] Official RV32I architectural test suite runs clean, no `x`/unknown propagation (NFR-01)
  - [x] Any failing test is diagnosed against `pyref.py`'s trace, not guessed at

#### NAN-59 · FPGA top: blink + UART-echo bring-up (independent of CPU core)
- **Owner:** Shorya · **P0** (Highest) · Size M · Labels: `area-sys`, `gate-G0` · Blocked by: NAN-48 · Blocks: NAN-60 · PRD §5 FR-03, interface_spec §9
- `rtl/fpga_top.sv` on the chosen board. Deliberately independent of the CPU core, so it runs in parallel with integration.
- **Acceptance:**
  - [ ] Clock/reset brought up on the chosen board
  - [ ] An LED blinks at a visible rate
  - [ ] A byte sent over UART is echoed back

#### NAN-60 · FPGA bring-up: wire integrated core into fpga_top, run GCC C program over UART
- **Owner:** Sarvesh · **P0** (Highest) · Size L · Labels: `area-sys`, `gate-G2` · Blocked by: NAN-58, NAN-59, NAN-61, NAN-63, NAN-85 · Blocks: NAN-70, NAN-81 · PRD §5 FR-03, §4.1
- Wire the integrated, architecturally-tested core into `fpga_top.sv`; run a GCC-compiled C program over UART. **This is P0's "done" condition (closes G2).**
- **Result so far:** `fpga_top.sv` runs the core with:
  - a 25 MHz CPU clock (100 MHz ÷ 4)
  - a synchronized reset
  - `hello.hex` baked into block RAM through the `elf2mem.sh` image

  `tb/fpga_top` simulates exactly that design and reads `hello.c`'s 111-byte output off the TX pin at 115200 baud. The UART bit period became `round(CLK_FREQ_HZ / BAUD_RATE)`: the old 16× divisor was −3.12% at 25 MHz, the new one is +0.006%. `fpga/build.tcl` builds the bitstream and prints the block-RAM count and timing slack.

  **On the board (Vivado 2026.2):** 16 × RAMB36, WNS +0.667 ns at 25 MHz, about 1.2k LUTs. The Basys 3's UART output for `hello` matches the simulation's 111 expected bytes exactly. The first build exposed one bug: the LED pins were assigned with a Tcl `for` loop, which XDC doesn't allow, so they're now one line each. `fpga/program.tcl` programs the board in batch mode.
- **Acceptance:**
  - [x] Integrated core wired into `fpga_top.sv`
  - [x] A GCC-compiled C program, loaded via the memory-image flow, runs and prints over UART, in full-design simulation and on the physical board

#### NAN-61 · Software toolchain: linker.ld + startup.s + ELF to memory-image flow
- **Owner:** Sharib · **P0** (Highest) · Size M · Labels: `area-tool` · Blocked by: none · Blocks: NAN-60 · PRD §5 FR-05, §8.2
- `software/linker.ld`, `software/startup.s`, and the `objcopy -O verilog`/`elf2hex` flow.
- **Acceptance:**
  - [ ] `linker.ld` matches `interface_spec.md` §8's address map exactly
  - [ ] `startup.s` sets `sp`, zeroes `.bss`, calls `main`
  - [ ] ELF→memory-image flow scripted and documented

#### NAN-62 · pyref.py: RV32I reference interpreter diffable against RTL sim traces
- **Owner:** Sharib · **P0** (Highest) · Size M · Labels: `area-tool` · Blocked by: none · Blocks: NAN-58 · PRD §5 FR-06
- `software/model/pyref.py`.
- **Acceptance:**
  - [ ] Interprets every RV32I instruction used by P0/P1 test programs
  - [ ] Register-write log diffs cleanly against an RTL simulation trace

#### NAN-63 · Finalize interface_spec.md: resolve remaining TBDs
- **Owner:** Sarvesh · **P0** (Highest) · Size S · Labels: `area-cpu`, `gate-G0` · Blocked by: NAN-48 · Blocks: NAN-60 · **Status: Done** · interface_spec §8–9
- UART baud divisor, LED width, DRAFT status.
- **Result:** the divisor is 54 at 100 MHz (+0.47%), with a per-clock table in §9 for NAN-85's clock choice. `led` is 16 bits. The spec and `nanonpu_pkg.sv` are marked locked. Also added the missing `MMIO_NPU_BASE`/`SIZE` to `nanonpu_pkg.sv`, and corrected §8's baud error ("0.5% slow" is actually 0.47% fast).
- **Acceptance:**
  - [x] UART baud divisor computed and recorded
  - [x] LED width recorded
  - [x] DRAFT status removed from `docs/interface_spec.md`

#### NAN-85 · data_mem: switch to synchronous-read block RAM (memory Plan B) for Basys 3
- **Owner:** Sarvesh · **P0** (Highest) · Size M · Labels: `area-cpu` · Blocked by: none (found in NAN-48) · Blocks: NAN-60 · PRD §9 memory Plan B, interface_spec §5, §7
- 64 KiB doesn't fit in the Basys 3's LUT RAM, so main memory must be synchronous-read BRAM. Fetch reads `pc_next` on the rising edge; the data port reads/writes on the falling edge; the CPU clock is ~25 MHz. Best done alongside NAN-57, so the integrated core simulates with real memory timing.
- **Result:** `data_mem` is sync-read dual-port BRAM (fetch on the rising edge from `pc_next`, data on the falling edge) in Vivado's byte-write TDP template. The integrated core still passes everything on this timing, at the same cycle counts:
  - the 38/38 official RV32I suite
  - both `tb/core` programs, bit-exact against `pyref`

  The CPU clock generation in `fpga_top` moved to NAN-60, where the core goes into `fpga_top`.
- **Acceptance:**
  - [x] `data_mem.sv` uses sync-read dual-port timing and infers BRAM in Vivado (no LUT-RAM fallback). Confirmed in NAN-60's first build: 16 × RAMB36.
  - [x] `pc_fetch.sv` exposes `pc_next`, and its testbench covers it
  - [x] `tb/data_mem` updated and passing
  - [x] `docs/interface_spec.md` §5/§7 and `docs/cpu.md` match what was built

#### NAN-86 · Fix alu and pc_fetch cocotb testbenches failing under cocotb 2
- **Owner:** Sarvesh · Labels: `area-cpu` · Blocked by: none (found in NAN-57)
- Two standalone testbenches failed under cocotb 2 (Icarus 12). The RTL was fine: both modules work inside `tb/core`.
- **Result:** both were test bugs. `tb/alu` read 1-bit `zero` with `.value.integer`, which cocotb 2 removed; it now uses `int(...)`. `tb/pc_fetch`'s `test_reset_holds_reset_pc` runs first and drove its inputs at simulation time 0, where cocotb 2 + Icarus drop writes, so `rst_n` stayed `Z` and `pc` X. It now waits 1 ns first and samples after each edge settles. Both gotchas are in `docs/cpu.md`.
- **Acceptance:**
  - [x] `tb/alu` passes under cocotb 2 (2/2)
  - [x] `tb/pc_fetch` passes under cocotb 2 (10/10)
  - [x] Every `tb/*` passes with `SIM=icarus make` (0 failures; `core` also passes with `PROGRAM=hello`)

### EP-NPU · NPU — [NAN-45](https://sharibmasum.atlassian.net/browse/NAN-45)

#### NAN-64 · Design & lock NPU register interface contract (§7.3)
- **Owner:** Shorya · **P1** (High) · Size M · Labels: `area-npu`, `gate-G1` · Blocked by: none (starts day one) · Blocks: NAN-66, NAN-67, NAN-69, NAN-76 · PRD §5 FR-07, §7.3
- Control/status/addrs/dims, locked into `docs/interface_spec.md` §8. No custom RISC-V opcode. **Design-only — the ticket that unblocks three other epics on day one.**
- **Acceptance:**
  - [ ] Register table agreed and written into `docs/interface_spec.md` §8
  - [ ] No custom RISC-V opcode introduced
  - [ ] `docs/prd.md` §7.3 updated to say "locked", not "draft"

#### NAN-65 · Size NPU MAC/systolic array against FPGA DSP budget
- **Owner:** Shorya · **P1** (High) · Size S · Labels: `area-npu`, `gate-G0` · Blocked by: NAN-48 · Blocks: NAN-67 · PRD §5 FR-09
- **Acceptance:**
  - [ ] Array rows × columns chosen against the board's DSP budget
  - [ ] Recorded in `docs/interface_spec.md` §9

#### NAN-66 · Extend pyref.py to simulate the NPU register interface
- **Owner:** Sharib · **P1** (High) · Size M · Labels: `area-npu`, `area-tool`, `gate-G1` · Blocked by: NAN-64 · Blocks: NAN-68, NAN-76 · **Status: Done** · PRD §5 FR-08
- The parallelism-enabling ticket — lets the compiler and the driver develop against a software model instead of waiting for real RTL. Runs START synchronously (no busy-for-N-cycles modeling), matching pyref's existing "infinitely fast" UART convention.
- **Acceptance:**
  - [x] `pyref.py` simulates every register in NAN-64's contract
  - [x] A test program that pokes the simulated registers produces the expected result (interface_spec.md §8's worked example, a NumPy-style matmul check, and a program driving it through real store/load instructions)

#### NAN-67 · NPU RTL: implement MAC/systolic array
- **Owner:** Shorya · **P1** (High) · Size L · Labels: `area-npu`, `gate-G1`, `gate-G3` · Blocked by: NAN-64, NAN-65 · Blocks: NAN-68, NAN-70 · PRD §5 FR-10
- `npu/rtl/` + `tb/npu/`.
- **Acceptance:**
  - [ ] MAC/systolic array implemented in `npu/rtl/`
  - [ ] Reads/writes only the addresses it's told (verified under a "poison the rest of memory" test)
  - [ ] Passes in simulation against NAN-66's model

#### NAN-68 · NPU driver: hand-written RV32I program + NumPy validation
- **Owner:** Shorya · **P1** (High) · Size M · Labels: `area-npu` · Blocked by: NAN-66, NAN-67 · Blocks: none · PRD §5 FR-11
- `software/programs/`.
- **Acceptance:**
  - [ ] Hand-written RV32I program drives the NPU through a known matrix multiply
  - [ ] Result matches NumPy bit-for-bit (int32 accumulation)
  - [ ] Validated first against NAN-66's simulator, then against NAN-67's real RTL

#### NAN-69 · CPU/NPU shared-memory bus arbitration
- **Owner:** Sarvesh (secondary) · **P1** (High) · Size M · Labels: `area-npu` · Blocked by: NAN-64, NAN-55 · Blocks: NAN-70 · PRD §5 FR-12
- Reviewed by Shorya.
- **Result:** `rtl/mem_arbiter.sv` inside `core`. **The CPU always wins; the NPU waits** for a cycle with no CPU main-memory load/store (`interface_spec.md` §12).
  - `tb/arbitration`: the real core runs dense loads/stores while the real NPU runs a 9×5×11 matmul. The NPU was refused 51 times and granted 299 times. The CPU's cycle count was unchanged, its trace matched `pyref`, and the NPU's result matched `pyref`'s NPU model.
  - `tb/mem_arbiter` checks the rule exhaustively.
- **Acceptance:**
  - [x] Priority scheme defined (who stalls whom)
  - [x] Tested under at least one contended case

#### NAN-70 · Integrate NPU RTL into FPGA top + extend MMIO address decode
- **Owner:** Shorya · **P1** (High) · Size L · Labels: `area-npu`, `area-sys`, `gate-G3` · Blocked by: NAN-67, NAN-69, NAN-60 · Blocks: NAN-78, NAN-80, NAN-82 · PRD §5, interface_spec §9
- **Acceptance:**
  - [ ] NPU RTL wired into `fpga_top.sv`
  - [ ] `mmio.sv`'s address decode extended with the NPU register block
  - [ ] NAN-68's driver produces the correct result on real hardware

### EP-COMP · Compiler & Toolchain — [NAN-46](https://sharibmasum.atlassian.net/browse/NAN-46)

#### NAN-71 · Pick & prep demo model (digit classifier)
- **Owner:** Sharib · **P2** (Medium) · Size S · Labels: `area-compiler` · Blocked by: none · Blocks: NAN-72 · **Status: Done** · PRD §3 (demo workload)
- Pure laptop work. `compiler/quantize/model.py` + `train.py`; baseline recorded in `compiler/quantize/BASELINE.md`.
- **Acceptance:**
  - [x] Digit-classifier model chosen (two-layer MLP, 784→16 ReLU→10)
  - [x] Fits comfortably in the 64 KiB main-memory window alongside the program (12.4 KiB weights)
  - [x] Trained; float32 baseline accuracy recorded (93.61%)

#### NAN-72 · Int8 post-training quantization + export script
- **Owner:** Sharib · **P2** (Medium) · Size M · Labels: `area-tool` · Blocked by: NAN-71 · Blocks: NAN-73 · **Status: Done** · PRD §5 FR-13, §8.3
- `compiler/quantize/quantize.py` + `export/`. Per-tensor symmetric, zero_point always 0 (matches the NPU's raw int8×int8→int32 contract, no zero-point correction terms).
- **Acceptance:**
  - [x] Per-tensor int8 scale + zero-point computed for every weight/activation tensor
  - [x] Exported as flat binary blobs + metadata header matching `docs/prd.md` §8.3
  - [x] Quantized accuracy checked against the float32 baseline (93.58% vs. 93.61%, −0.03 pp — NFR-06)

#### NAN-73 · Compiler frontend: parse exported model into internal IR
- **Owner:** Sharib · **P2** (Medium) · Size L · Labels: `area-compiler` · Blocked by: NAN-72 · Blocks: NAN-74 · **Status: Done** · PRD §5 FR-14
- `compiler/frontend/ir.py` + `frontend.py`. Deliberately narrow (`docs/prd.md` §9, top risk #3) — `KNOWN_OPS`/`KNOWN_OFFLOADS`/`KNOWN_DTYPES` are closed sets; anything else is a parse error.
- **Acceptance:**
  - [x] Parses matmul/conv, bias-add, and the demo's activation functions (ReLU) into the internal IR
  - [x] Does not attempt ops outside the demo model's needs (unrecognized op/offload/dtype raises `FrontendError`)

#### NAN-74 · Compiler: emit LLVM IR, lower via stock llc -mtriple=riscv32
- **Owner:** Sharib · **P2** (Medium) · Size L · Labels: `area-compiler` · Blocked by: NAN-73 · Blocks: NAN-75, NAN-76 · **Status: Done** · PRD §5 FR-15
- `compiler/codegen/codegen.py`. Integer-only (no floating point): matmul as an int8×int8→int32 loop, requantization via fixed-point multiply+shift.
- **Acceptance:**
  - [x] Emits valid LLVM IR from the internal IR (passes `opt`'s verifier)
  - [x] Unmodified `llc -mtriple=riscv32` lowers it to RV32I assembly, no manual patching — further verified by compiling, linking, and running the actual binary through `pyref.py`, matching `quantize.py`'s reference on real test images

#### NAN-75 · Compiler: CPU-only fallback codegen path
- **Owner:** Sharib · **P2** (Medium) · Size M · Labels: `area-compiler` · Blocked by: NAN-74 · Blocks: NAN-77 · **Status: Done** · PRD §5 FR-17
- `compiler/codegen/codegen.py`'s `mode=` argument (`MODE_CPU_ONLY`/`MODE_CPU_NPU`).
- **Acceptance:**
  - [x] Every NPU-offloadable op has a CPU-only codegen path (`MODE_CPU_ONLY` forces it regardless of the IR's own `offload` annotation)
  - [x] A build flag selects CPU-only vs. CPU+NPU for the same source model — `MODE_CPU_NPU` honors each op's `offload` and raises a clear "see NAN-76" error for NPU-marked ops until that codegen lands

#### NAN-76 · Compiler: NPU-offload codegen
- **Owner:** Sharib · **P2** (Medium) · Size L · Labels: `area-compiler`, `gate-G1` · Blocked by: NAN-74, NAN-64, NAN-66 · Blocks: NAN-77 · **Status: Done** · PRD §5 FR-16
- `compiler/codegen/`. `_emit_matmul_npu()` writes operand/result addresses and `M`/`K`/`N` into the NPU registers, sets START, and polls DONE/ERROR — the same register sequence as `software/programs/npu_driver.S` (NAN-68) and `pyref.py`'s simulator (NAN-66). All NPU-register accesses are `volatile` so `llc` can't hoist the poll loop's load.
- **Acceptance:**
  - [x] Every matmul/conv node lowers to NAN-64's register sequence
  - [x] Validated against NAN-66's simulator before trusting it on hardware (end-to-end compile-link-run through `pyref.py` on real MNIST images, matching `quantize.py`'s reference)

#### NAN-77 · Validate compiler output against pyref.py end to end
- **Owner:** Sharib · **P2** (Medium) · Size M · Labels: `area-compiler` · Blocked by: NAN-75, NAN-76 · Blocks: NAN-78 · **Status: Done** · PRD §5 FR-18
- `compiler/codegen/test_codegen.py`'s `_validate_mode_against_pyref()` is the one shared compile-link-run-through-`pyref.py` path both modes use; `test_fr18_gate_both_modes_validated_against_pyref_before_fpga` runs it for `MODE_CPU_ONLY` and `MODE_CPU_NPU` side by side as the literal FR-18 gate.
- **Acceptance:**
  - [x] Both the CPU-only and NPU-offload binaries validated against `pyref.py`
  - [x] No binary trusted on FPGA hardware before this passes (NAN-78/G4 is still ahead of it)

#### NAN-78 · Final validation: compiler's NPU-offload binary vs. real NPU RTL on FPGA
- **Owner:** Shorya (secondary) · **P2** (Medium) · Size M · Labels: `area-compiler`, `area-npu`, `gate-G4` · Blocked by: NAN-77, NAN-70 · Blocks: NAN-79 · PRD §5 FR-19
- **The one point in the backlog where compiler work actually waits on NPU hardware (closes G4).**
- **Acceptance:**
  - [ ] The already-simulator-validated NPU-offload binary re-run against real NPU RTL
  - [ ] Result matches the simulator's result bit-for-bit

### EP-DEMO · Demo & Docs — [NAN-47](https://sharibmasum.atlassian.net/browse/NAN-47)

#### NAN-79 · End-to-end demo: compiled digit classifier on FPGA
- **Owner:** Sharib · **P2** (Medium) · Size M · Labels: `area-demo` · Blocked by: NAN-78 · Blocks: NAN-80, NAN-83, NAN-84 · **Status: In Review** · PRD §5 FR-20, §4.3
- `software/programs/nan79_demo.S` + `run_digit_demo.py` (`docs/compiler.md`'s "NAN-79 end-to-end demo" section): builds the compiled classifier (mode=cpu_npu) against a real held-out MNIST test image the quantized reference already gets right, confirms `pyref.py` prints the exact expected `DIGIT=<n>\n` text, and emits the FPGA-loadable `.hex` image plus that expected text for a real UART capture to be diffed against. `make -C tb/fpga_top PROGRAM=nan79_demo` runs the same image against the real RTL in simulation.
- **Remaining:** programming the physical Basys 3 (`fpga/build.sh nan79_demo` + `fpga/program.tcl`, Vivado) and capturing its UART output — needs the board and Vivado on a machine with USB access to it, which this session doesn't have. Whoever has the board: run the hardware steps in `docs/compiler.md`, then `run_digit_demo.py check <capture>` and flip this to Done.
- **Acceptance:**
  - [ ] Compiled digit classifier runs on the FPGA
  - [ ] Correct digit printed over UART for a held-out test image

#### NAN-80 · Cycle-count benchmark: CPU-only vs. CPU+NPU speedup
- **Owner:** Shorya · **P2** (Medium) · Size S · Labels: `area-demo` · Blocked by: NAN-79, NAN-70 · Blocks: none · PRD §5 FR-21, NFR-05
- **Acceptance:**
  - [x] CPU-only and CPU+NPU cycle counts both captured from the same inference
  - [x] CPU+NPU is measurably faster, using the §8.2 cycle counter
- **Expanded scope (done by Sarvesh):** a draw-a-digit demo. `draw_digit.py` on the PC sends a drawing over UART, `nan80_draw` classifies it with both the CPU+NPU and CPU-only builds, and the digit appears on the 7-segment display through a new DISPLAY register (`0x1000_3000`, `seg7.sv`).
- **Result:** on the real Basys 3, 6/6 test drawings match the integer reference. NPU 16,915 vs CPU-only 1,361,684 cycles for the same inference, an **80.5×** speedup, identical to the RTL simulation. Timing closes at 25 MHz (WNS +0.049 ns) with timing-driven directives in `fpga/build.tcl`. Details in `compiler.md`.

#### NAN-81 · CPU-phase docs sync
- **Owner:** Sarvesh · **P0** (Highest) · Size S · Labels: `area-demo` · Blocked by: NAN-60 · Blocks: none · PRD §5 FR-22
- **Acceptance:**
  - [ ] `README.md`, `docs/prd.md`, `docs/interface_spec.md` match the shipped CPU-phase code

#### NAN-82 · NPU-phase docs sync
- **Owner:** Shorya · **P1** (High) · Size S · Labels: `area-demo` · Blocked by: NAN-70 · Blocks: none · PRD §5 FR-22
- **Acceptance:**
  - [ ] Same three docs updated, including the locked NPU register sub-table

#### NAN-83 · Compiler-phase docs sync
- **Owner:** Sharib · **P2** (Medium) · Size S · Labels: `area-demo` · Blocked by: NAN-79 · Blocks: none · PRD §5 FR-22
- **Acceptance:**
  - [ ] `README.md`, `docs/prd.md`, `docs/jira.md` match the shipped compiler-phase code

#### NAN-84 · (P3 stretch) Robot policy / on-device training demo
- **Owner:** unassigned (backlog, not in THE SPRINT) · **P3** (Low) · Size L (unscoped) · Labels: `area-demo` · Blocked by: NAN-79 · Blocks: none · PRD §5 FR-23, §2
- **Acceptance:**
  - [ ] Only attempted if P2 is demoable end to end
  - [ ] Either a robot-policy sim loop or an on-device weight-update step, through the same compiler+NPU path as NAN-79

---

## 6. Summary by owner

| Owner | P0 | P1 | P2 | P3 |
|---|---|---|---|---|
| Sarvesh | NAN-48, NAN-49, NAN-50, NAN-52, NAN-56, NAN-57, NAN-58, NAN-60, NAN-63, NAN-81, NAN-85 | NAN-69 | — | — |
| Shorya | NAN-59 | NAN-64, NAN-65, NAN-67, NAN-68, NAN-70, NAN-82 | NAN-78, NAN-80 | — |
| Sharib | NAN-51, NAN-53, NAN-54, NAN-55, NAN-61, NAN-62 | NAN-66 | NAN-71, NAN-72, NAN-73, NAN-74, NAN-75, NAN-76, NAN-77, NAN-79, NAN-83 | — |
| *(unassigned)* | — | — | — | NAN-84 |

**Workload (primary + secondary, from `docs/prd.md` §12):** Sarvesh 12,
Shorya 11, Sharib 14 — close enough that no one is structurally idle while
waiting on someone else's hardware, with Sharib intentionally highest since
compiler/toolchain work is explicitly his focus.

**Critical path to G4 (NAN-78) — two independent chains must both land:**

- **Hardware chain:** NAN-48 → NAN-49..56 (parallel) → NAN-57 → NAN-58 → NAN-60 → NAN-65/NAN-67/NAN-69 → NAN-70.
- **Compiler chain:** NAN-64 → NAN-66 → NAN-71 → NAN-72 → NAN-73 → NAN-74 → (NAN-75, NAN-76) → NAN-77.
- NAN-78 needs **both** chains' ends (NAN-70 and NAN-77) before it can close; NAN-79/NAN-80 follow.

---

## 7. Gate dependency graph, restated

Straight from `docs/prd.md` §7.2 — the only real ordering constraint in the
whole backlog:

| Gate | Condition | Tickets it unblocks |
|---|---|---|
| G0 | Board picked (NAN-48) | NAN-59, NAN-60, NAN-63, NAN-65 |
| G1 | NPU register contract locked (NAN-64) | NAN-66, NAN-67, NAN-69, NAN-76 — **all three start the same day, independent of the CPU phase** |
| G2 | CPU on FPGA (NAN-58 + NAN-60) | NAN-70 moving off simulation onto real hardware |
| G3 | NPU on FPGA (NAN-67/68 + NAN-70) | NAN-78 |
| G4 | Compiler validated against real NPU (NAN-78) | NAN-79 onward |

Everything else — NAN-61/62 (toolchain), NAN-71–77 (most of the compiler
chain), and NAN-64/66 (the NPU contract + its simulator) — runs in the
**design/software track** and starts whenever its one listed blocker
clears, regardless of what phase the hardware-integration track is in.
