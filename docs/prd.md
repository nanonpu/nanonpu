# PRD: nanonpu

Version 1.0.

> **For agents:** read this file before every task. It is the source of truth for scope, priorities, ownership and the contracts between components. The RTL-level contract — every CPU module's ports, widths and timing — lives in [`docs/interface_spec.md`](interface_spec.md); this file does not repeat it, only references it. To change a contract in §8 or §9 here, or in `interface_spec.md`, open a PR that edits the relevant file and tags the owner of every area that reads it (§12).

---

## 1. Product

**One-liner:** *A tiny CPU we built drives a tiny NPU we built, and a compiler we built is what gets a PyTorch model from a laptop onto both.*

nanonpu is a small computer built from first principles: a single-cycle RV32I CPU in SystemVerilog, a small neural-network accelerator (NPU) attached to it over memory-mapped registers, and a from-scratch compiler that lowers a quantized PyTorch model down to RISC-V + NPU code. The whole chain is ours — nothing is a black box we can't explain.

```
PyTorch model -> int8 quantization -> our compiler -> binary program -> CPU -> NPU -> result
```

The first three steps run on a laptop. The rest runs on an FPGA board, with results coming back over UART.

**Why an NPU, specifically:** inference is dominated by multiply-accumulate (MAC) loops — matrix multiplies and convolutions. An NPU is a small, purpose-built array of MAC units that does that work far more efficiently than a general-purpose CPU issuing one instruction at a time. The project's headline, measurable result is a **cycle-count speedup**: the same workload (e.g. a digit classifier) run once on the CPU alone and once on CPU + NPU, with the FPGA's own cycle counter (§8.2, `MMIO_CYCLE_CNT_BASE`) as the stopwatch for both.

This is deliberately a **small-scale embedded accelerator** story (think phones, wearables, microcontrollers with a neural co-processor) — not a scaled-down datacenter TPU. That shapes every sizing decision in this document: int8 only, no floating point, one small on-chip memory shared by CPU and NPU, no DMA engine, no OS.

**What "done" looks like, per tier** (§2 defines these precisely):

- **Minimum:** the CPU runs a real, GCC-compiled C program on the FPGA and prints over UART.
- **Core:** the CPU plus a hand-driven NPU; an NPU matrix multiply matches a software reference.
- **Full:** our own compiler targets both the CPU and the NPU; a PyTorch digit classifier runs end to end from a single command.
- **Stretch:** a robot policy running in a simulator loop, or an NPU training step.

Each tier is a complete, demoable result on its own — the project can stop after any tier and still have something real to show.

---

## 2. Scope

**Priorities.** P0/P1/P2/P3 still describe what "done" means for the Minimum/Core/Full/Stretch tiers (§1), and *hardware* for each tier still has to land on the FPGA in order — you can't bring up NPU silicon on a board that doesn't have a working CPU on it yet. But almost none of the actual work has to wait for that. §7.2 splits every phase into a **design/software track** (register contracts, compiler code, quantization scripts, anything checked against simulation) that starts on day one for all three areas, and a **hardware-integration track** that is genuinely sequential. Read §7.2 before assuming a task is blocked — most aren't.

**In scope**

- Single-cycle RV32I CPU in SystemVerilog, verified module-by-module with cocotb then as an integrated core against the official RISC-V architectural tests (P0).
- Memory-mapped I/O: UART (8N1, byte-at-a-time) and a free-running 64-bit cycle counter (P0).
- FPGA bring-up: the integrated core on a real board, running a GCC-compiled C program that prints over UART (P0).
- A small NPU — a MAC/systolic array sized to fit the chosen board's DSP budget — attached via memory-mapped registers, with a hand-written driver and a software reference to check results against (P1).
- Int8 post-training quantization of a small PyTorch model, exported as weight/activation blobs with scale/zero-point metadata (P2).
- Our own compiler: a frontend that reads the exported model (or a small test-program language, for earlier milestones) and emits LLVM IR, lowered through LLVM's stock RV32I backend, assembled and linked with our own linker script and startup code (P2).
- Compiler-side NPU offload: the compiler recognizes matmul/conv-shaped work and lowers it to the same memory-mapped register protocol the hand-written driver uses — no custom RISC-V opcodes, so the stock LLVM RISC-V backend never needs patching (P2).
- A demo: a digit classifier (MNIST-scale) running end to end from the PyTorch model, with a measured CPU-only vs. CPU+NPU cycle-count speedup (P2).
- Public-facing write-up of the finished pipeline (README, this PRD, a short results page) clear enough that someone outside the team can follow the whole chain (P2, ongoing).

**Non-goals**

- Pipelining, caches, branch prediction, out-of-order execution. The CPU is single-cycle for the life of this project.
- Floating point. int8 weights/activations, int32 accumulation only.
- An operating system, virtual memory, interrupts beyond what UART/NPU status polling needs.
- A DMA engine or a second memory port for the NPU. The NPU reads/writes the same main-memory region as the CPU (§3), accessed through the same address-mapped path.
- RISC-V extensions beyond RV32I (M may be added later only if a specific bottleneck demands it — not planned for P0–P2).
- Training on real hardware for anything beyond the P3 stretch; all training happens in PyTorch on a laptop.
- Supporting more than one target FPGA board at a time.

**Stretch (P3):** a robot policy evaluated in a simulator loop with the policy's forward pass run on nanonpu; or an on-device training step (weight update) on the NPU. Attempted only after P2 (Full) is demoable end to end.

---

## 3. Locked decisions

| Topic | Decision | Why |
|---|---|---|
| CPU pipeline style | Single-cycle, non-pipelined RV32I. No forwarding, no hazards to resolve. | Keeps the one-month CPU phase (§11) achievable; a pipeline is a distinct, later project if ever attempted. |
| Register file semantics | No same-cycle write-then-read forwarding (`docs/interface_spec.md` §2) — decode always sees the previous instruction's committed state. | Correct by construction for single-cycle; adding a bypass mux would be solving a hazard that doesn't exist yet. |
| Instruction/data memory | One dual-port main-memory block services both instruction fetch and load/store every cycle. On the chosen board this is synchronous-read block RAM: fetch reads the next PC on the rising edge, and load/store uses the falling edge (memory Plan B, §9; `interface_spec.md` §7; NAN-85). | 64 KiB doesn't fit in the Basys 3's LUT RAM, so combinational reads (Plan A) can't be built. Plan B keeps the core single-cycle with no port-list change, at a slower (~25 MHz) clock. |
| NPU memory access | The NPU reads/writes the **same** main-memory region as the CPU, through the MMIO address space (§8) — no separate NPU-local memory, no DMA engine. | Avoids a second memory design and a coherence story. Bus contention between CPU and NPU is a tracked risk (§10), not assumed away. |
| NPU control interface | Memory-mapped registers only. **No custom RISC-V opcodes or LLVM backend patches.** | Keeps LLVM's stock RV32I backend usable unmodified — the compiler offloads to the NPU by emitting ordinary volatile loads/stores to known addresses, the same protocol the hand-written driver uses. |
| Compiler/NPU development target | The compiler, and anyone testing NPU-offload codegen or the hand-written driver, develops and validates against `pyref.py`'s **simulated** NPU register model (§7.3's contract, implemented in software) — not against real NPU RTL. Real hardware is swapped in only at the final sync gate (§7.2, G3/G4). | Decouples compiler work (P2) and driver work (P1) from NPU RTL actually being finished on a board. Both can run the day the register contract (§7.3) is agreed, instead of waiting in series for Shorya's RTL. |
| Quantization | Post-training int8 quantization, per-tensor scale/zero-point, from a PyTorch model. No quantization-aware training, no per-channel scales, unless accuracy forces it. | Smallest pipeline that gets a real model onto 8-bit MAC hardware; per-channel/QAT are documented fallbacks (§10), not the default. |
| Demo workload | A digit classifier (MNIST-scale MLP or tiny CNN), chosen so the model, weights and one inference fit comfortably in the 64 KiB main-memory window and so the CPU-vs-CPU+NPU speedup story is clean and easy to narrate. | Small enough to fit the memory map in `interface_spec.md` §8 without a redesign; large enough that the NPU speedup is real and visible. |
| Compiler frontend scope | The frontend only needs to understand the small set of operations the demo model uses (matmul/conv, bias-add, a couple of activation functions) — it is not a general ML-compiler frontend. | Matches effort to what P2 actually needs; a general frontend is out of scope for this team size and timeline. |
| Codegen path | Our compiler emits LLVM IR; LLVM's own `llc` lowers that to RV32I assembly; our own `as`/`ld` (prebuilt riscv32-unknown-elf toolchain) assembles and links against `software/linker.ld`. | Reuses a production-grade backend instead of writing our own instruction selector/register allocator — the compiler-experience value is in the frontend and the IR, not in re-deriving `llc`. |
| Hardware description / verification | SystemVerilog, simulated with Verilator or Icarus Verilog, tested with cocotb (one testbench directory per module, `tb/<module>/`), waveforms in GTKWave. | Already the stack in use for all ten CPU tasks; keep it for the NPU and FPGA-integration phases too. |
| FPGA board | Digilent Basys 3 (Artix-7 XC7A35T), Vivado toolchain (NAN-48). 90 DSP slices and 50 × 36 Kb block RAM, checked in `interface_spec.md` §9. | Board already in hand. An 8×8 int8 MAC array (64 DSPs) fits with headroom, and 64 KiB main memory uses about 32% of block RAM. |
| Toolchain for assembling/linking | Prebuilt `riscv32-unknown-elf` GCC toolchain's `as`/`ld`/`objcopy`, used both to build early test C programs (P0/P1) and as the back end of our own compiler's output (P2). | We are not writing an assembler or linker; that effort buys nothing for the compiler story. |

---

## 4. User flows (what "running the demo" looks like)

**4.1 Minimum tier demo**

1. A C program is cross-compiled with the prebuilt RISC-V GCC toolchain and linked against `software/linker.ld`.
2. The resulting ELF is converted to a memory-image file (`objcopy -O verilog` or `elf2hex`) and loaded into the FPGA's main-memory block at synthesis/programming time.
3. The board is reset. The CPU fetches from `RESET_PC`, runs the program, and the program writes bytes to the UART MMIO region (`interface_spec.md` §8).
4. A laptop, connected over USB-serial, prints what the UART sends.

**4.2 Core tier demo**

1. A hand-written RV32I test program loads a small weight matrix and an input vector into main memory, then pokes the NPU's control registers (dimensions, base addresses, start bit) and polls the done bit.
2. The NPU streams the operands out of main memory, computes, and writes the result back to main memory.
3. The same program reads the result over UART; a Python reference (extending `software/model/pyref.py`) computes the same matrix multiply and the two are diffed off-board.
4. The cycle counter is read before and after the NPU-driven section to get the first real cycle-count numbers.

**4.3 Full tier demo (the headline one)**

1. On a laptop: train or load a small PyTorch digit classifier, run post-training int8 quantization, export weights/activations as binary blobs plus scale/zero-point metadata.
2. Our compiler frontend reads the exported model, emits LLVM IR with the matmul/conv steps lowered to NPU memory-mapped-register sequences and everything else lowered to ordinary RV32I.
3. `llc` lowers that IR to RV32I assembly; the prebuilt toolchain assembles and links it against `software/linker.ld`; the result is converted to a memory image, same as §4.1.
4. The program runs on the FPGA: it loads a test digit image (already in memory), runs inference partly on the CPU and partly on the NPU, and prints the predicted digit over UART, along with the cycle count.
5. The same inference, built with NPU offload disabled (CPU-only fallback path in the compiler), is run for comparison. The two cycle counts are the speedup number for the write-up.

---

## 5. Functional requirements

Areas: **CPU** = RTL core (see `interface_spec.md` for the per-module contract), **NPU** = accelerator RTL + register interface, **COMP** = our compiler, **TOOL** = toolchain/software glue, **SYS** = FPGA integration, **DEMO** = the end-to-end demo and benchmark.

Ownership below is each FR's primary; it is deliberately mixed across areas so the three-person team's workload stays close to even while each person still leads one area (§12). The full ticket-level breakdown — including which of the ten CPU modules each person owns, every blocking relationship, and status — is `docs/jira.md`, mirrored into Jira project `NAN`, sprint **THE SPRINT**.

**FR-07 and FR-08 start on day one**, in parallel with the CPU phase — they are pure design/software work and are the key to §7.2's parallel-tracks model. Don't read the P1/P2 priority tags below as "wait for P0/P1 to finish"; read §7.2 for which FRs are actually gated and which aren't.

| ID | Requirement | Pri | Area | Owner |
|---|---|---|---|---|
| FR-01 | The ten CPU modules in `interface_spec.md` (§1–§8) each pass their own cocotb testbench standalone before integration. Split across the team (ALU, regfile, control, PC/fetch, data mem — Sarvesh; decoder, branch unit — Sharib; MMIO/UART/cycle-counter — Shorya) so no one person is a bottleneck on ten modules alone. | P0 | CPU | Sarvesh (+Sharib, Shorya) |
| FR-02 | The integrated single-cycle core passes the official RISC-V RV32I architectural test suite in simulation. | P0 | CPU | Sarvesh |
| FR-03 | `fpga_top.sv` brings the integrated core onto the chosen board; a GCC-compiled C program loaded via the memory-image flow (§4.1) runs and prints over UART. The board's blink/UART-echo bring-up itself is independent of the CPU core (`interface_spec.md` §9) and runs in parallel, earlier. | P0 | SYS | Sarvesh (blink/echo: Shorya) |
| FR-04 | The cycle counter (`MMIO_CYCLE_CNT_BASE`, §8.2) is free-running, 64-bit, and readable by a running program without stalling it. | P0 | CPU | Sarvesh |
| FR-05 | The pipeline's ELF→memory-image flow (`objcopy`/`elf2hex`) is scripted and documented, and its output matches what `pyref.py` expects of the memory layout. | P0 | TOOL | Sharib |
| FR-06 | `software/model/pyref.py` is a cycle-faithful-enough RV32I interpreter to diff register state against RTL simulation traces for any program used in P0/P1. | P0 | TOOL | Sharib |
| FR-07 | The NPU register interface — control (start/done), status, source/destination base addresses, matrix dimensions — is designed and locked into `interface_spec.md` §8 as its own sub-table (§7.3). No custom RISC-V opcode is introduced for any of this. **Design-only; starts day one, not gated on the CPU phase.** | P1 | NPU | Shorya |
| FR-08 | `pyref.py` is extended to simulate the NPU register interface from FR-07, so the compiler (FR-16) and the hand-written driver (FR-11) can both be built and validated without real NPU RTL existing yet. **The parallelism-enabling ticket — blocked only by FR-07, nothing hardware.** | P1 | TOOL | Sharib |
| FR-09 | The NPU's array size (rows × columns of MAC units) is chosen against the target board's DSP budget, documented in `interface_spec.md` §9 once the board is picked. | P1 | NPU | Shorya |
| FR-10 | The NPU RTL reads its operands from and writes its result to the shared main-memory region (§3); it never corrupts CPU-visible memory outside the addresses it was told to use. | P1 | NPU | Shorya |
| FR-11 | A hand-written RV32I driver program exercises the NPU on a known matrix multiply; its result matches a Python/NumPy reference bit-for-bit (int32 accumulation, no rounding ambiguity) — first against FR-08's simulator, then against real RTL once FR-10 is on hardware. | P1 | NPU | Shorya |
| FR-12 | Bus arbitration between CPU-issued and NPU-issued memory accesses is defined (who stalls whom) and tested under at least one contended case before P1 is called done. Owned by whoever owns the CPU's memory module (FR-01's data-mem task), reviewed by the NPU owner. | P1 | NPU | Sarvesh (secondary; reviewed by Shorya) |
| FR-13 | A PyTorch training/export script produces a quantized int8 version of the demo model: per-tensor scale + zero-point for every weight and activation tensor, exported as flat binary blobs with a small metadata header. Pure laptop work; not blocked by anything else in this table. | P2 | TOOL | Sharib |
| FR-14 | The compiler frontend parses the exported model's op graph (matmul/conv, bias-add, a small fixed set of activations) and the minimal program structure needed to drive inference, and builds an internal IR. | P2 | COMP | Sharib |
| FR-15 | The compiler emits valid LLVM IR from its internal IR, such that unmodified `llc -mtriple=riscv32` lowers it to RV32I assembly without manual patching. | P2 | COMP | Sharib |
| FR-16 | For every matmul/conv node, the compiler lowers to the same memory-mapped register sequence as the hand-written NPU driver (FR-11) — write operand addresses and dimensions, set the start bit, poll or wait on the done bit, read the result address. Validated against FR-08's simulator first; this is the compiler/NPU contract and must stay in lock-step with FR-07. | P2 | COMP | Sharib |
| FR-17 | The compiler can target a **CPU-only fallback path** for every NPU-offloaded op (flag-selectable), so the same source model produces both a CPU+NPU binary and a CPU-only binary for the speedup comparison (§4.3 step 5). | P2 | COMP | Sharib |
| FR-18 | The compiler's generated assembly/binary is validated against `pyref.py` (FR-08's simulator) before it is trusted on real FPGA hardware. | P2 | COMP | Sharib |
| FR-19 | The compiler's NPU-offload binary (FR-16), already validated against the simulator, is re-validated against real NPU RTL on the FPGA once FR-10/FR-11 are on hardware. **The one place compiler work actually waits on NPU hardware — see G4 in §7.2.** | P2 | COMP | Shorya (secondary) |
| FR-20 | End-to-end demo: a PyTorch digit classifier, exported, compiled, and run on the FPGA, prints the correct predicted digit over UART for a held-out test image. | P2 | DEMO | Sharib |
| FR-21 | The demo reports a CPU-only vs. CPU+NPU cycle count for the same inference, read from the §8.2 cycle counter, as the project's headline number. | P2 | DEMO | Shorya |
| FR-22 | `README.md`, this PRD, and `interface_spec.md` stay accurate and in sync with the shipped code at every phase boundary — each phase's close-out commit updates the docs in the same PR, written by that phase's lead (CPU: Sarvesh, NPU: Shorya, Compiler: Sharib). | P0–P2 | DEMO | rotating by phase |
| FR-23 (P3) | A robot policy (or an NPU weight-update step) runs through the same compiler and NPU path as FR-20, in a simulator loop. | P3 | DEMO | unassigned (backlog) |

---

## 6. Non-functional requirements

All of these are targets; measure and record them as each tier completes.

| ID | Requirement |
|---|---|
| NFR-01 | Simulation: every CPU module's cocotb testbench and the full RV32I architectural suite run clean (no `x`/unknown propagation) before any FPGA bring-up attempt. |
| NFR-02 | FPGA timing: the integrated core (and later, core + NPU) closes timing at the board's target clock with no manual exceptions beyond standard I/O constraints. |
| NFR-03 | Resource budget: the NPU array's DSP/BRAM usage is checked against the board's totals *before* RTL is written at scale, not discovered at synthesis time (`interface_spec.md` §9 risk). |
| NFR-04 | Correctness over speed: an NPU result or compiler-generated binary is never accepted as "working" without a bit-exact (int) match against `pyref.py` or a NumPy reference first. |
| NFR-05 | Speedup target: CPU+NPU inference on the demo model is measurably faster (lower cycle count) than the CPU-only fallback build of the exact same model — the comparison must use the same compiler, same binary structure, differing only in NPU offload, so the number is attributable to the NPU alone. |
| NFR-06 | Quantization accuracy: the int8 model's prediction on the demo's test set must not regress below a documented accuracy floor vs. the float32 model — if it does, per-channel scales or quantization-aware training are the fallback (§10), not shipping a degraded demo silently. |
| NFR-07 | No secrets, cookies, or board-vendor license files committed to git. Pin toolchain versions (RISC-V GCC, LLVM, PyTorch) in a documented setup script so a fresh machine can reproduce the build. |
| NFR-08 | Documentation: every finished tier has a short, self-contained write-up (what it does, how to reproduce it, what it measured) that someone outside the team can follow without asking a teammate — this is the project's main public artifact besides the code itself. |
| NFR-09 | Self-documentation: `docs/cpu.md`, `docs/npu.md`, and `docs/compiler.md` exist and are each updated in the same PR as the code they describe (§14) — a reviewer should be able to understand an area from its doc without reading all the code in it. |

---

## 7. Architecture

### 7.1 System

```mermaid
flowchart LR
  subgraph Laptop
    PT["PyTorch model<br/>+ int8 quantization script"]
    COMPF["Our compiler frontend<br/>(model graph -> internal IR)"]
    LLVMIR["LLVM IR"]
    LLC["llc (stock LLVM RV32I backend)"]
    ASLD["riscv32-unknown-elf as/ld<br/>+ linker.ld"]
    IMG["ELF -> memory image<br/>(objcopy / elf2hex)"]
    PYREF["pyref.py<br/>RV32I + NPU-register model"]
  end
  subgraph FPGA
    CPU["RV32I CPU (single-cycle)<br/>rtl/*.sv"]
    MMIO["MMIO: UART, cycle counter,<br/>NPU control registers"]
    NPU["NPU: MAC/systolic array"]
    MEM["Shared main memory<br/>(64 KiB)"]
  end
  PT --> COMPF --> LLVMIR --> LLC --> ASLD --> IMG -->|"programmed into"| MEM
  COMPF -.->|"cross-check"| PYREF
  CPU <-->|"fetch + load/store"| MEM
  CPU <-->|"control regs"| MMIO
  MMIO <-->|"start/status, base addrs"| NPU
  NPU <-->|"operands + result"| MEM
  MMIO -->|"UART TX"| HOST["Laptop terminal"]
```

### 7.2 Two tracks, and the sync gates between them

§2's tiers (P0/P1/P2/P3) describe *finished results*, but almost nothing about getting there is actually sequential. Every phase splits into two tracks that run on different clocks:

- **Design/software track** — register contracts, compiler code, quantization scripts, driver code: anything that can be built and validated against simulation or `pyref.py`. Starts on day one for every area; nothing here waits on another area's hardware.
- **Hardware-integration track** — RTL that has to run on the actual FPGA, in the actual physical order (CPU bring-up, then NPU bring-up, then the compiler's NPU-offload binary on real silicon). This is the only track where phases are genuinely serial.

| Gate | What has to be true | What it unblocks |
|---|---|---|
| G0 | `interface_spec.md` (CPU contract) agreed; FPGA board picked | CPU module RTL (already underway, FR-01); NPU array sizing (FR-09) |
| G1 | NPU register interface locked into `interface_spec.md` §8 (FR-07) | `pyref.py`'s NPU simulator (FR-08), NPU RTL (FR-10), and compiler NPU-offload codegen (FR-16) — all three start the same day G1 closes, independently of each other and of the CPU phase finishing |
| G2 | Integrated CPU core passes architectural tests + FPGA UART bring-up (FR-02, FR-03) | NPU RTL moving from simulation onto the real board; P0 is done |
| G3 | NPU RTL on the FPGA, driver-verified against real silicon (FR-10, FR-11) | Final compiler-vs-real-NPU validation (FR-19); P1 is done |
| G4 | Compiler's NPU-offload binary re-validated against real NPU RTL (FR-19) | The end-to-end demo (FR-20/FR-21); P2 is done |

Concretely: CPU module RTL (Sarvesh's primary bucket) and the NPU register contract (Shorya's FR-07) both start day one. The moment G1 closes — which only needs a design decision, not working hardware — `pyref.py`'s NPU simulator (Sharib's FR-08) and the compiler's full frontend/IR/codegen/quantization work (Sharib's primary bucket, FR-13–FR-18) start too, entirely against simulation. NPU RTL itself (Shorya's primary bucket) also starts day one in simulation and only needs the real board at G2. The one truly serial dependency left is G4: the compiler's generated binary can't be checked against *real* NPU silicon until that silicon exists on the board — everything before that is parallel.

### 7.3 NPU register interface (draft — finalize in `interface_spec.md` §8 before P1 starts)

Not yet locked; placeholder so COMP (§5, FR-16) and NPU (§5, FR-07) work can be scoped against the same shape before the exact bit layout is pinned down.

| Register | Access | Purpose |
|---|---|---|
| `NPU_CTRL` | R/W | bit 0 = start (write 1 to launch), rest reserved |
| `NPU_STATUS` | R | bit 0 = done/ready |
| `NPU_SRC_A_ADDR`, `NPU_SRC_B_ADDR` | R/W | main-memory base addresses of the two operands |
| `NPU_DST_ADDR` | R/W | main-memory base address for the result |
| `NPU_DIM_M`, `NPU_DIM_K`, `NPU_DIM_N` | R/W | matrix dimensions for the current op |

The compiler (FR-16) and the hand-written driver (FR-11) must target the exact same register set — whoever locks this table edits both this section and `interface_spec.md` §8 in the same PR, and tags Sharib (compiler) and Shorya (NPU) as reviewers.

---

## 8. Data contract: memory and binaries

### 8.1 Address map

Canonical and binding: `docs/interface_spec.md` §8. Summary for reference only — if this table and `interface_spec.md` ever disagree, `interface_spec.md` wins and this file is out of date and must be fixed in the same PR as whatever changed it.

| Region | Base | Size |
|---|---|---|
| Main memory (shared: CPU fetch/data + NPU operands/result) | `MAIN_MEM_BASE` = `0x0000_0000` | 64 KiB |
| UART | `MMIO_UART_BASE` = `0x1000_0000` | 16 B |
| Cycle counter | `MMIO_CYCLE_CNT_BASE` = `0x1000_1000` | 8 B |
| NPU control registers | TBD, allocate a new base above `MMIO_CYCLE_CNT_BASE` when §7.3 is locked | TBD |

### 8.2 Binary / toolchain flow

1. **Source:** either a hand-written C/asm test program (P0/P1) or our compiler's LLVM-IR output (P2).
2. **Codegen:** `llc -mtriple=riscv32` (P2 path only; P0/P1 use prebuilt GCC directly).
3. **Assemble + link:** `riscv32-unknown-elf-as` / `riscv32-unknown-elf-ld` against `software/linker.ld`, which must match §8.1's address map exactly.
4. **Load image:** `objcopy -O verilog` (or `elf2hex`) produces a `$readmemh`-compatible file consumed by `data_mem.sv`'s initial memory contents.
5. **Reference check:** `software/model/pyref.py` interprets the same ELF/image and must agree with RTL simulation traces register-for-register before the image is trusted on the FPGA.

### 8.3 Quantized model export (P2)

A model exported for the compiler frontend (FR-13/FR-14) ships as:

- One binary blob per weight tensor, int8, row-major, plus a scale (float32, stored on the laptop side only — the FPGA program uses it pre-folded into fixed-point where needed) and a zero-point (int8).
- One binary blob per activation tensor's quantization parameters (scale + zero-point), derived from a calibration pass, not computed on-device.
- A small JSON/text metadata header: tensor shapes, op graph order, and which ops are NPU-offloaded vs. CPU-only — this is what the compiler frontend (FR-14) actually parses.

---

## 9. Risks and fallback ladder

| Stage | Plan A | Plan B | Plan C |
|---|---|---|---|
| Instruction/data memory on FPGA | Combinational-read model as specified (`interface_spec.md` §7). **Ruled out on the Basys 3:** 64 KiB doesn't fit in LUT RAM | **Chosen (NAN-85):** half-cycle registered address to match synchronous-read BRAM: fetch on `pc_next` at the rising edge, data port on the falling edge | Explicit 2-phase clock |
| NPU array sizing | Size chosen against the picked board's DSP count up front | Shrink array (fewer MAC units, more cycles per op) | Drop to a 1D MAC pipeline instead of a 2D systolic array |
| CPU/NPU memory contention | Simple priority scheme (e.g. CPU always wins, NPU stalls) tested under one contended case | Add a small arbitration FSM with fairness | Give the NPU a short private scratch buffer for one operand to cut contention |
| Quantization accuracy | Per-tensor int8 post-training quantization | Per-channel scales for the worst-offending layers | Quantization-aware training (laptop-side only, still ships an int8 model) |
| Compiler IR generation | Frontend emits LLVM IR directly for the fixed, small op set the demo needs | Narrow the demo model further (fewer layers/ops) until the frontend covers it cleanly | Hand-write the LLVM IR for the one demo model as a documented stopgap, with the frontend generating it for a strictly simpler sub-case |
| NPU offload codegen | Compiler lowers matmul/conv nodes straight to the register protocol (§7.3) | Compiler emits a call to a hand-written assembly helper that does the register dance, rather than inlining it | Ship the NPU-offload path manually wired for the one demo model, compiler handles everything else |
| FPGA board choice | Pick a board with DSP/BRAM headroom checked against §9/NFR-03 before committing | Scale the NPU array down post-hoc to fit a board already chosen for other reasons | Simulation-only NPU demo (no FPGA bring-up for the NPU phase), CPU phase still ships on real hardware |
| Phase slips | Design/software track (§7.2) runs in parallel per the gate table, so only the hardware-integration track (G2→G3→G4) is actually serial | Cut P2 scope to the smallest demo-able model (e.g. a single-layer classifier) | Ship P1 (Core) as the final result; document P2 as future work rather than rushing it |

**Top risks**

1. **CPU/NPU shared-memory contention** is the one architectural choice (§3) that trades simplicity now for a correctness risk later — it needs its own test case before P1 is called done (FR-12), not just a "seems fine" at integration.
2. **BRAM inference fighting the combinational-read memory model** (flagged in `interface_spec.md` §7) is the most concrete known FPGA-bring-up risk for the CPU phase. *Confirmed by the board pick (NAN-48), and now planned work rather than a risk: Plan B, NAN-85.*
3. **Compiler frontend scope creep** — the temptation to build a more general ML-compiler frontend than the demo needs. FR-14 is deliberately narrow; resist widening it before P2 ships once.
4. **Quantization accuracy collapse** on a model this small — int8 post-training quantization can hurt more on tiny models than on large ones. Test accuracy on the laptop *before* any FPGA time is spent on a given model.
5. **Board choice slipping past the point where the NPU array size can still be freely chosen.** *Resolved: Basys 3 picked (NAN-48), leaving 90 DSPs for NAN-65 to size against.*

---

## 10. Compute and tooling

| Tool/resource | Use |
|---|---|
| Verilator / Icarus Verilog | RTL simulation for every module and the integrated core |
| cocotb | Testbenches, one directory per module under `tb/` |
| GTKWave | Waveform debugging |
| Official RISC-V architectural test suite | Integrated-core correctness gate (FR-02) |
| Prebuilt `riscv32-unknown-elf` GCC toolchain | Assembler/linker for every phase; also the P0/P1 C-program compiler before our own compiler exists |
| LLVM / `llc` (stock RV32I backend) | Codegen target for our compiler's IR output (P2); never patched |
| PyTorch | Training/loading the demo model, int8 post-training quantization |
| Digilent Basys 3 (Artix-7 XC7A35T) + Vivado ML Standard (free) | Real hardware target for every tier past P0's simulation stage |
| `docs/gpu-ledger.md`-style log (create if any paid compute is used) | Only needed if a cloud GPU is ever rented for training; not expected to be necessary for a model this small |

No paid cloud compute is expected for this project — model training and quantization are small enough to run on a laptop. If that changes, log it the same way the FPGA/board costs would be: one line per session, in a `docs/` ledger, before it happens again.

---

## 11. Phases (CPU phase in detail; NPU/compiler phases follow)

The CPU phase (P0) is single-cycle RV32I only, no pipelining, and runs through four sub-phases in order:

| Sub-phase | Goal |
|---|---|
| Spec | Interface spec for all ten CPU tasks agreed (`interface_spec.md`); each task built standalone against it with its own testbench. |
| Integration | Wire tasks into one single-cycle core; add any missing RV32I instructions; pass the official RISC-V architectural tests in simulation. |
| Bring-up | Bring the core onto the FPGA board with UART connected; run a GCC-compiled C program that prints over UART. |
| Close-out | Fix remaining failing tests; check the cycle counter; write up the CPU-phase design; rotate ownership onto the NPU phase. |

This table describes the CPU phase's **hardware-integration track** only. Per §7.2's gate table, the NPU and compiler phases' **design/software tracks** are already running in parallel with it, starting at G1 (NPU register contract locked) — they are not waiting for Close-out above. Add a sub-phase table for the NPU/compiler hardware-integration tracks once G2 closes and that work actually starts.

---

## 12. Ownership

Three people, three primary areas, each with secondary tickets in another area so no one is idle waiting on someone else's hardware (§7.2) and total workload stays close to even. Primary ownership is the default for who drives design decisions and reviews PRs in that area — it doesn't mean other people can't touch the code. The full ticket-level split (including which of the ten CPU modules each person owns) is `docs/jira.md` / Jira project `NAN`.

| Person | Primary | Secondary |
|---|---|---|
| **Sarvesh** | CPU core: most of the ten modules in `interface_spec.md`, the integrated single-cycle datapath, the RISC-V architectural test suite pass, FPGA top-level integration and timing closure, FPGA board selection (FR-01–FR-04). | CPU/NPU bus arbitration (FR-12) — natural fit since he owns the CPU's memory module it's arbitrating into. |
| **Shorya** | NPU: MAC/systolic array RTL, the NPU's memory-mapped register interface (§7.3, FR-07), NPU sizing (FR-09), the hand-written driver and its hardware-side validation (FR-10/FR-11), the cycle-count benchmark write-up (FR-21). | Two CPU modules — MMIO/UART/cycle-counter (FR-01) and the FPGA blink/UART-echo bring-up (FR-03) — both of which he'll extend with NPU registers later anyway; final compiler-vs-real-NPU validation (FR-19). |
| **Sharib** | Compiler and toolchain, end to end: the quantization export pipeline, the compiler frontend, LLVM IR generation, integration with LLVM's stock RV32I backend, the compiler's NPU-offload codegen (must match Shorya's FR-07 contract), the CPU-only fallback path, `pyref.py` (including its NPU-register simulator, FR-08) and the ELF→memory-image toolchain, and the end-to-end demo (FR-05, FR-06, FR-08, FR-13–FR-18, FR-20). | Two CPU modules — decoder and branch unit (FR-01). |

Documentation upkeep (FR-22) rotates to whoever's phase just closed out.

---

## 13. Agent working rules

- `docs/interface_spec.md` is the binding hardware/MMIO contract; this PRD is the binding product/scope/ownership contract. A change that touches both (e.g. adding the NPU register block) needs a PR that edits both files together.
- Stay inside your area (§12) unless asked to cross into another's. Compiler work (COMP, FR-13–FR-18) defaults to Sharib; don't reassign it without asking.
- One branch per task, small PRs, rebase often. Commits are authored by the human, not the agent.
- Never commit secrets, board-vendor license files, `.env` files, or model weights beyond the small int8 blobs the demo actually needs.
- Every module gets a cocotb testbench under `tb/<module>/` before it's considered done — this project has no "merge now, test later" step.
- The design/software track (§7.2) runs in parallel from day one — don't gate FR-07, FR-08, or any of FR-13–FR-18 behind the CPU phase (§11) closing. Only the hardware-integration track (NPU RTL on the real board, FR-19) waits on its gate.
- `docs/` is updated in the same PR as the code or decision it describes — this file, the README, `interface_spec.md`, and `docs/jira.md` should never describe a state the repo (or the board) has already moved past.
- `docs/jira.md` mirrors this backlog as real Jira tickets (project `NAN`, sprint **THE SPRINT**). A change to an FR's scope, owner, or blocking relationship here gets reflected there — and vice versa — in the same PR/session.
- Every area also keeps its own living doc (`docs/cpu.md`, `docs/npu.md`, `docs/compiler.md`) current, on a per-task cadence, not just at phase boundaries — see §14 (NFR-09).

**Repo layout**

| Path | Contents |
|---|---|
| `docs/` | `prd.md` (this file), `interface_spec.md` (CPU/MMIO contract), `jira.md` (full backlog, mirrored in Jira project `NAN`), `cpu.md` / `npu.md` / `compiler.md` (per-area narrative docs, §14) |
| `rtl/` | CPU-core SystemVerilog, one file per module, plus `nanonpu_pkg.sv` (shared encodings). Sarvesh's area. |
| `npu/` | NPU RTL + register-interface sources (`rtl/` subfolder), a separate top-level folder from CPU `rtl/` because it's a separate owner (Shorya). Scaffolded; empty until the register contract (NAN-64) locks. |
| `compiler/` | The compiler and its quantization script: `quantize/`, `frontend/`, `codegen/`. Sharib's area. Scaffolded; empty until its tickets start (most can start immediately, per §7.2). |
| `tb/` | cocotb testbenches, one directory per module — `tb/<cpu-module>/` for the ten CPU modules, `tb/npu/` for the NPU once it exists. |
| `software/` | `linker.ld`, `startup.s`, `model/pyref.py` (RV32I + NPU-register reference interpreter), `programs/` (hand-written RV32I test programs — UART bring-up, the NPU driver). |
| `fpga/` | Board constraints and build flow |

---

## 14. Self-documentation

Three people are working in parallel across `rtl/`, `npu/`, and `compiler/`
— nobody should have to read someone else's code to understand what it does
or why. This is a requirement (NFR-09), not a nice-to-have.

**One living doc per area, in `docs/`:**

| Doc | Owner | Covers |
|---|---|---|
| `docs/cpu.md` | Sarvesh | `rtl/`, `tb/<cpu-module>/`, `fpga/`, `software/` |
| `docs/npu.md` | Shorya | `npu/`, `tb/npu/` |
| `docs/compiler.md` | Sharib | `compiler/` |

Each doc covers, in plain prose:

- **What's actually built right now** — not an aspirational description of what the area will eventually do.
- **The key design decisions specific to that area, and why** — project-wide locked decisions already live in §3; only area-specific calls (e.g. a particular FSM shape, a specific codegen trick) go here.
- **The important files and entry points** — enough that someone can find the right file without grepping the whole folder.
- **Known gotchas** — workarounds, non-obvious constraints, anything that surprised the person who built it.

**Cadence:** updated in the same PR/commit as the code it describes — not
batched for later, not deferred to a phase close-out. This is a faster,
finer-grained cadence than FR-22 (which covers `README.md`/this
PRD/`interface_spec.md`/`jira.md` at phase boundaries); these three docs
move with every task that touches their area. A doc that's gone stale is
worse than no doc at all — if a change makes a line wrong, fix it in the
same commit rather than leaving a TODO.

These three files are deliberately separate from `docs/interface_spec.md`
(the binding hardware *contract* — ports, widths, timing) and
`docs/jira.md` (the ticket backlog): contracts stay contracts, backlog
stays backlog, and `cpu.md`/`npu.md`/`compiler.md` are the narrative
"how this works and why" for each area.

**Done condition:** before any ticket touching `rtl/`, `npu/`, or
`compiler/` is marked Done in Jira, its area's doc reflects the change.
