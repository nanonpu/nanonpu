# nanonpu CPU — interface spec (single source of truth)

Status: **locked** (NAN-63). There are no open TBDs. The board is the
Digilent Basys 3 (§9, NAN-48), the UART bit period is `round(CLK_FREQ_HZ /
BAUD_RATE)` clocks (217 at the 25 MHz CPU clock, §8, §9; changed from the
16× divisor in NAN-60), `led` is 16 bits (§9), and the NPU register block
is locked (§8, NAN-64).
Every task can be built against this file without waiting on another. A
change to the contract is a PR that edits this file, and `nanonpu_pkg.sv`
if an encoding moves, together.

This file is the human-readable half of the contract. The code-level half —
shared encodings that RTL modules actually `import` so they can't drift from
this doc — lives in [`rtl/nanonpu_pkg.sv`](../rtl/nanonpu_pkg.sv). When you
change an encoding here, change it there too, in the same commit.

This is the only spec file — port tables and timing for all ten modules, in
one place, for people building different tasks in parallel to check against.

## Table of contents

1. [ALU](#1-alu)
2. [Register file](#2-register-file)
3. [Instruction decoder / immediate generator](#3-instruction-decoder--immediate-generator)
4. [Control unit](#4-control-unit)
5. [Program counter / instruction fetch](#5-program-counter--instruction-fetch)
6. [Branch unit](#6-branch-unit)
7. [Data memory / load-store unit](#7-data-memory--load-store-unit)
8. [Memory-mapped I/O](#8-memory-mapped-io)
9. [FPGA top level](#9-fpga-top-level)
10. [Software side](#10-software-side)
11. [Integrated core](#11-integrated-core)
12. [CPU/NPU memory arbitration](#12-cpunpu-memory-arbitration)

---

## 1. ALU

`rtl/alu.sv` · `tb/alu`

| Port    | Dir | Width | Description                                       |
|---------|-----|-------|----------------------------------------------------|
| a       | in  | 32    | operand A                                           |
| b       | in  | 32    | operand B                                           |
| alu_op  | in  | `alu_op_e` (nanonpu_pkg) | operation select              |
| result  | out | 32    | ALU result                                          |
| zero    | out | 1     | result == 0                                         |

Combinational, no clock. Shift amount is `b[4:0]`. `alu_op_e` values:
`ALU_ADD, ALU_SUB, ALU_AND, ALU_OR, ALU_XOR, ALU_SLT, ALU_SLTU, ALU_SLL, ALU_SRL, ALU_SRA`.

## 2. Register file

`rtl/regfile.sv` · `tb/regfile`

| Port     | Dir | Width | Description                   |
|----------|-----|-------|---------------------------------|
| clk      | in  | 1     | clock                           |
| rs1_addr | in  | 5     | read port 1 address             |
| rs2_addr | in  | 5     | read port 2 address             |
| rs1_data | out | 32    | read port 1 data                |
| rs2_data | out | 32    | read port 2 data                |
| rd_addr  | in  | 5     | write port address              |
| rd_data  | in  | 32    | write port data                 |
| rd_we    | in  | 1     | write enable                    |

Reads: async/combinational. Writes: synchronous on `clk` when `rd_we`. `x0`
is hardwired zero; writes to it are ignored.

**Same-cycle write+read-same-addr: no forwarding.** `rs1_data`/`rs2_data`
reflect the stored array as of the last clock edge; a write committing this
same cycle (`rd_we`, `rd_addr` matching `rs1_addr`/`rs2_addr`) is not visible
until the next cycle. This is correct for a single-cycle (non-pipelined)
datapath: decode for the current instruction must see the register state
left by the *previous* instruction's writeback, not its own — e.g. `addi x5,
x5, 1` reads the old `x5` for the ALU, then writes the new value, which only
the next instruction's decode observes. No bypass mux needed in `regfile.sv`.

**Power-up state: every register is 0.** That's what the FPGA flops start
at, and the `initial` block makes simulation agree. Without it, C code that
saves and restores a callee-saved register before ever writing it spreads X
through the sim, which NAN-57 hit.

## 3. Instruction decoder / immediate generator

`rtl/decoder.sv` · `tb/decoder`

| Port   | Dir | Width | Description                                 |
|--------|-----|-------|------------------------------------------------|
| instr  | in  | 32    | raw instruction word                            |
| opcode | out | 7     | instr[6:0]                                      |
| rd     | out | 5     | destination register                            |
| funct3 | out | 3     | instr[14:12]                                    |
| rs1    | out | 5     | source register 1                               |
| rs2    | out | 5     | source register 2                               |
| funct7 | out | 7     | instr[31:25]                                    |
| imm    | out | 32    | sign-extended immediate, format-selected        |
| fmt    | out | `instr_fmt_e` (nanonpu_pkg) | decoded format, for control |

Combinational. `instr_fmt_e`: `FMT_R, FMT_I, FMT_S, FMT_B, FMT_U, FMT_J`.
Opcode constants (`OPCODE_OP_IMM`, `OPCODE_OP`, `OPCODE_LOAD`, `OPCODE_STORE`,
`OPCODE_BRANCH`, `OPCODE_JAL`, `OPCODE_JALR`, `OPCODE_LUI`, `OPCODE_AUIPC`)
live in `nanonpu_pkg.sv` and are shared with the control unit.

## 4. Control unit

`rtl/control.sv` · `tb/control`

| Port       | Dir | Width | Description                                      |
|------------|-----|-------|-----------------------------------------------------|
| opcode     | in  | 7     | from decoder                                         |
| funct3     | in  | 3     | from decoder                                         |
| funct7     | in  | 7     | from decoder                                         |
| alu_op     | out | `alu_op_e` | ALU operation select (§1)                       |
| alu_src_b  | out | 1     | 0 = register, 1 = immediate                          |
| mem_read   | out | 1     | data memory read enable                              |
| mem_write  | out | 1     | data memory write enable                             |
| reg_write  | out | 1     | register file write enable                           |
| mem_to_reg | out | 1     | writeback source: 0 = ALU result, 1 = memory         |
| branch     | out | 1     | instruction is a conditional branch                  |
| jump       | out | 1     | instruction is jal/jalr                              |

Combinational. Source of truth is the table below, one row per RV32I
instruction. `rtl/control.sv` implements it and `tb/control` checks every
opcode/funct3/funct7 combination (2^17) against an independent copy of it.
`–` means that field isn't part of the encoding. Signals not listed are 0.

| Instr | opcode | funct3 | funct7 | alu_op | alu_src_b | reg_write | other |
|---|---|---|---|---|---|---|---|
| lui | `OPCODE_LUI` | – | – | ADD | 1 | 1 | |
| auipc | `OPCODE_AUIPC` | – | – | ADD | 1 | 1 | |
| jal | `OPCODE_JAL` | – | – | ADD | 0 | 1 | jump |
| jalr | `OPCODE_JALR` | 000 | – | ADD | 1 | 1 | jump |
| beq/bne/blt/bge/bltu/bgeu | `OPCODE_BRANCH` | `F3_B*` | – | SUB | 0 | 0 | branch |
| lb/lh/lw/lbu/lhu | `OPCODE_LOAD` | `F3_BYTE/HALF/WORD/BYTE_U/HALF_U` | – | ADD | 1 | 1 | mem_read, mem_to_reg |
| sb/sh/sw | `OPCODE_STORE` | `F3_BYTE/HALF/WORD` | – | ADD | 1 | 0 | mem_write |
| addi/slti/sltiu/xori/ori/andi | `OPCODE_OP_IMM` | 000/010/011/100/110/111 | – | ADD/SLT/SLTU/XOR/OR/AND | 1 | 1 | |
| slli | `OPCODE_OP_IMM` | 001 | 0000000 | SLL | 1 | 1 | |
| srli/srai | `OPCODE_OP_IMM` | 101 | 0000000/0100000 | SRL/SRA | 1 | 1 | |
| add/sub | `OPCODE_OP` | 000 | 0000000/0100000 | ADD/SUB | 0 | 1 | |
| sll/slt/sltu/xor/or/and | `OPCODE_OP` | 001/010/011/100/110/111 | 0000000 | SLL/SLT/SLTU/XOR/OR/AND | 0 | 1 | |
| srl/sra | `OPCODE_OP` | 101 | 0000000/0100000 | SRL/SRA | 0 | 1 | |
| anything else | | | | ADD | 0 | 0 | all low |

"Anything else" covers unknown opcodes, reserved funct3 values, any funct7
RV32I doesn't define (including the M extension's `0000001`), `fence`
(a no-op in a single-cycle core) and `ecall`/`ebreak`.

**Decoded in the core, not here.** These ports don't cover ALU operand A
(`0` for `lui`, `pc` for `auipc`), the `jal`/`jalr` writeback (`pc_plus4`), or
the branch unit's `is_jal`/`is_jalr`. `rtl/core.sv` derives all three from
`opcode` (§11), so this table stays as it is.

## 5. Program counter / instruction fetch

`rtl/pc_fetch.sv` · `tb/pc_fetch`

| Port          | Dir | Width | Description                        |
|---------------|-----|-------|---------------------------------------|
| clk           | in  | 1     | clock                                   |
| rst_n         | in  | 1     | active-low reset                        |
| branch_taken  | in  | 1     | from branch unit                        |
| branch_target | in  | 32    | from branch unit                        |
| jump_taken    | in  | 1     | jal/jalr                                |
| jump_target   | in  | 32    | from branch unit                        |
| pc            | out | 32    | current PC                              |
| pc_plus4      | out | 32    | PC + 4                                  |
| pc_next       | out | 32    | next PC, to `data_mem.instr_addr` (§7)  |

Synchronous register. Priority: `jump_taken` > `branch_taken` > `pc + 4`.
Reset address is `nanonpu_pkg::RESET_PC` (default `0x0000_0000`).

`pc_next` (NAN-85) is the combinational output of that priority mux: the
value `pc` takes on the next rising edge. It is held at `RESET_PC` while
`rst_n` is low, so the block-RAM fetch port latches the reset instruction on
every edge of reset. It drives `data_mem`'s fetch port, which needs the next
PC one edge early (§7).

## 6. Branch unit

`rtl/branch_unit.sv` · `tb/branch_unit`

| Port         | Dir | Width | Description                                      |
|--------------|-----|-------|------------------------------------------------------|
| rs1_data     | in  | 32    | from register file                                     |
| rs2_data     | in  | 32    | from register file                                     |
| funct3       | in  | 3     | selects beq/bne/blt/bge/bltu/bgeu                      |
| pc           | in  | 32    | current PC                                             |
| imm          | in  | 32    | branch/jal offset, or jalr base                        |
| is_branch    | in  | 1     | from control unit                                      |
| is_jal       | in  | 1     | from control unit                                      |
| is_jalr      | in  | 1     | from control unit                                      |
| branch_taken | out | 1     | condition result (branch only)                         |
| target       | out | 32    | computed target address                                |

Combinational. `funct3` encodings (`F3_BEQ, F3_BNE, F3_BLT, F3_BGE, F3_BLTU,
F3_BGEU`) live in `nanonpu_pkg.sv`. Target = `pc + imm` for branch/jal;
`(rs1_data + imm) & ~1` for jalr.

## 7. Data memory / load-store unit

`rtl/data_mem.sv` · `tb/data_mem`

This module is "main memory" from §8's address map — it also services
instruction fetch, since there's no separate instruction-memory task in the
ten. Two independent accesses happen every cycle: fetch reads `instr_addr`
(the PC) while the load/store side reads or writes `addr` (the current
instruction's own memory operand, if any) — model it as a dual-port array
(1 instruction read port, 1 data read/write port), not a single shared port.

| Port        | Dir | Width | Description                                        |
|-------------|-----|-------|---------------------------------------------------------|
| clk         | in  | 1     | clock                                                     |
| instr_addr  | in  | 32    | fetch address, from `pc_fetch.pc_next` (§5)               |
| instr_data  | out | 32    | fetched instruction word, to decoder (§3)                 |
| addr        | in  | 32    | byte address, load/store                                  |
| write_data  | in  | 32    | store data                                                |
| mem_read    | in  | 1     | load enable                                               |
| mem_write   | in  | 1     | store enable                                              |
| funct3      | in  | 3     | size + sign: `F3_BYTE/F3_HALF/F3_WORD/F3_BYTE_U/F3_HALF_U`|
| read_data   | out | 32    | loaded data, sign/zero-extended                           |

**Timing: synchronous-read dual-port block RAM (memory Plan B, NAN-85).**
On the Basys 3 (§9), 64 KiB can't fit in distributed/LUT RAM (~50 KiB on
the whole chip), so main memory is block RAM, and block-RAM reads are
clocked. The two ports use opposite clock edges, so a single-cycle core
still finishes one instruction per clock:

| Port | Clock edge | Effect |
|---|---|---|
| fetch (`instr_addr` ← `pc_fetch.pc_next`, §5) | rising | Latches the word at the next PC at the moment `pc` updates, so `instr_data` holds the word at `pc` for the whole cycle |
| data read/write (`addr`, `write_data`) | falling (mid-cycle) | First half: decode, register read, ALU computes `addr`. Falling edge: the BRAM reads that word and commits any store. Second half: `read_data` is valid for the regfile write on the next rising edge |

- **Stores:** byte enables come from `addr[1:0]` + `funct3`, so there's no
  read-modify-write across unrelated bytes.
- **Loads:** sign/zero extension is combinational after the registered
  word, using `addr[1:0]` and `funct3`, which hold all cycle.
- **Read-first:** a store's own read returns the old word, which nothing
  uses.
- **Fetch** is always a full aligned word, with no byte enables.
- A store is visible to the fetch on the next rising edge and to a load in
  the next cycle.
- The RTL follows Vivado's byte-write true-dual-port RAM template so it
  infers RAMB36, not LUT RAM.

**Initial contents:** parameter `INIT_FILE` (default `""`). Memory starts at
all zeros; if `INIT_FILE` is set, `$readmemh` loads it on top. The file is
the `.hex` from `software/elf2mem.sh`, one 32-bit word per line with
word-index `@` addresses. The same mechanism initializes BRAM in the
bitstream (NAN-60).

**Clock cost.** Each half-cycle must fit real logic, so the CPU clock is
slower than the board's 100 MHz: about 25 MHz, generated in `fpga_top`
(NAN-60). The final value is set by timing closure (PRD NFR-02). The
measured speedup is a cycle count, so the slower clock doesn't affect the
demo.

## 8. Memory-mapped I/O

`rtl/mmio.sv`, `rtl/uart_tx.sv`, `rtl/uart_rx.sv` · `tb/mmio`

Address map (also in `nanonpu_pkg.sv` — keep `software/linker.ld` and
`software/model/pyref.py` in sync with this table):

| Region        | Base (`nanonpu_pkg` constant)      | Size      |
|---------------|-------------------------------------|-----------|
| Main memory   | `MAIN_MEM_BASE` = `0x0000_0000`      | `MAIN_MEM_SIZE` = `0x0001_0000` (64 KiB, 16384 words) |
| UART          | `MMIO_UART_BASE` = `0x1000_0000`     | `MMIO_UART_SIZE` = 16 B |
| Cycle counter | `MMIO_CYCLE_CNT_BASE` = `0x1000_1000`| `MMIO_CYCLE_CNT_SIZE` = 8 B |
| NPU registers (NAN-64) | `MMIO_NPU_BASE` = `0x1000_2000` | `MMIO_NPU_SIZE` = 32 B |
| 7-segment display (NAN-80) | `MMIO_DISPLAY_BASE` = `0x1000_3000` | `MMIO_DISPLAY_SIZE` = 4 B |

Main memory size matches `software/linker.ld`'s existing 64 KiB RAM
assumption and `rtl/data_mem.sv`'s `DEPTH_WORDS = 16384` default.

`mmio` ports (parameters `CLK_FREQ_HZ` = 100 MHz, `BAUD_RATE` = 115200):

| Port       | Dir | Width | Description |
|------------|-----|-------|-------------|
| clk, rst_n | in  | 1     | clock, active-low reset |
| addr       | in  | 32    | byte address of the load/store |
| write_data | in  | 32    | store data (`[7:0]` for TXDATA, `[19:0]` for DISPLAY) |
| mem_read   | in  | 1     | load this cycle |
| mem_write  | in  | 1     | store this cycle |
| read_data  | out | 32    | register value for `addr`; 0 if `addr` isn't MMIO |
| hit        | out | 1     | `addr` is in the UART, cycle-counter, display or (if enabled) NPU window |
| uart_tx    | out | 1     | serial out, to `fpga_top.uart_tx_pin` (§9) |
| uart_rx    | in  | 1     | serial in, from `fpga_top.uart_rx_pin` (§9) |
| display    | out | 20    | the DISPLAY register, to `fpga_top`'s 7-segment driver (§9) |

`read_data` and `hit` are combinational from `addr`. Side effects (sending a
byte, clearing `rx_ready`) happen on the rising edge that ends the
`mem_write`/`mem_read` cycle. The core (NAN-57) uses `hit` to take
`read_data` from `mmio` instead of `data_mem` and to suppress the
`data_mem` write.

Registers are word-aligned; `addr[1:0]` is ignored, so use `lw`/`sw` (an
`sb` to TXDATA also works, since the byte is in `[7:0]`):

| Address | Name | Access | Contents |
|---|---|---|---|
| `0x1000_0000` | UART TXDATA | W | Writing sends `write_data[7:0]`. Ignored while `tx_busy`; reads 0 |
| `0x1000_0004` | UART STATUS | R | bit 0 `tx_busy`, bit 1 `rx_ready`, rest 0 |
| `0x1000_0008` | UART RXDATA | R | Last received byte in `[7:0]`. A load clears `rx_ready` |
| `0x1000_000C` | — | — | reserved, reads 0 |
| `0x1000_1000` | CYCLE_LO | R | `cycle_count[31:0]` |
| `0x1000_1004` | CYCLE_HI | R | `cycle_count[63:32]` |
| `0x1000_3000` | DISPLAY | R/W | `[15:0]`: four hex digits, digit *i* in `[4i+3:4i]` (digit 0 is the rightmost). `[19:16]`: digit *i* lit when bit `16+i` is 1. `[31:20]` read 0. Reset 0 (all dark). Write it with `sw` |

Writes to STATUS, RXDATA and the counter are ignored. DISPLAY (NAN-80)
takes the whole store word, so set it with `sw`; an `sb`/`sh` would write
whatever the core drives on the other byte lanes.

UART: 115200 8N1, LSB first. One bit = `round(CLK_FREQ_HZ / BAUD_RATE)`
clocks: 217 at the 25 MHz CPU clock (115,207 baud, +0.006%), or 868 at
100 MHz. `CLK_FREQ_HZ` must be the clock `mmio` actually runs on (§9).
Before NAN-60 this was 16 × `round(CLK_FREQ_HZ / 16 / BAUD_RATE)`. That
gave −3.12% at 25 MHz, and the 16× bought nothing, since RX counts clocks
rather than oversampling. RX synchronizes the pin through two flops
and re-checks the start bit at half a bit, so shorter glitches are ignored.
It samples each bit mid-bit and drops frames whose stop bit is 0. A new byte
overwrites an unread one, and there's no overrun flag. `rx_ready` rises in the
middle of the stop bit, while TX may still be sending its own stop bit, so
software must poll `tx_busy` before every TXDATA write.

Cycle counter: free-running 64-bit, reset to 0, +1 every clock. The two
halves are separate loads, so a 64-bit read is hi → lo → hi, retried if hi
changed (the standard `rdcycleh` idiom). There is no latch.

### NPU registers

Locked in NAN-64. The eight 32-bit registers occupy 32 bytes from
`MMIO_NPU_BASE` = `0x1000_2000` through `0x1000_201F` inclusive
(`rtl/nanonpu_pkg.sv`). Table offsets are in bytes.
`mmio.hit` covers this window when `ENABLE_NPU` is set, as it is on the
Basys 3 top. Aligned stores reach the NPU registers only for word stores.
Software accesses this block with aligned 32-bit RV32I `lw` and `sw`.
Reserved bits read zero and writes to them have no effect. The CPU must
use word accesses even though the input matrices contain bytes.

| Offset | Register | Access | Definition |
|---|---|---|---|
| `0x00` | `NPU_CTRL` | R/W | Write bit 0 = 1 to request START. Reads return zero. |
| `0x04` | `NPU_STATUS` | R | Bit 0 DONE, bit 1 BUSY, bit 2 ERROR. Writes have no effect. |
| `0x08` | `NPU_SRC_A_ADDR` | R/W | Byte address of matrix A in shared main memory. |
| `0x0C` | `NPU_SRC_B_ADDR` | R/W | Byte address of matrix B in shared main memory. |
| `0x10` | `NPU_DST_ADDR` | R/W | Byte address of matrix C in shared main memory, aligned to 4 bytes. |
| `0x14` | `NPU_DIM_M` | R/W | Unsigned row count of A and C. |
| `0x18` | `NPU_DIM_K` | R/W | Unsigned column count of A and row count of B. |
| `0x1C` | `NPU_DIM_N` | R/W | Unsigned column count of B and C. |

- Reset clears every configuration register and all status bits.
- On START while idle, clear DONE and ERROR and validate the configuration.
  If valid, latch the configuration and set BUSY. While BUSY, ignore START
  and configuration writes. Status reads have no side effects.
- After the final result store is visible to the CPU, clear BUSY and set
  DONE. DONE stays set until reset or the next START while idle. Software
  must keep both inputs stable and leave the output buffer to the NPU
  until it observes completion.
- A rejected START sets ERROR with DONE and BUSY clear and performs no
  operand or result memory accesses. ERROR stays set until reset or the
  next START while idle. Software polls for DONE or ERROR.
- All dimensions must be positive. The full byte ranges of A (`M*K`
  bytes), B (`K*N` bytes), and C (`4*M*N` bytes) must fit inside the 64 KiB
  shared memory window. Range checks use exact arithmetic without address
  or size wraparound. C must be disjoint from both inputs.
- Matrices are dense row-major with no padding. A and B contain signed
  two's-complement int8 values. Each C element is the signed int32 sum of
  the products for one row and column, stored little-endian. The operation
  writes fresh sums without reading prior C values or applying requantization.

For example, store bytes `[2, 3]` at `0x100` and `[4, 5]` at
`0x200`. Set the destination to `0x300` and set `M=1, K=2, N=1`.
Write START, poll for DONE or ERROR, and on DONE load the word at
`0x300`. It should be `23` (`17 00 00 00` in hexadecimal byte order).

## 9. FPGA top level

`rtl/fpga_top.sv` · [fpga/](../fpga)

| Port        | Dir | Width | Description                      |
|-------------|-----|-------|-------------------------------------|
| clk_ext     | in  | 1     | board oscillator pin                 |
| rst_btn     | in  | 1     | reset button/switch                  |
| uart_tx_pin | out | 1     | UART TX to USB-serial bridge         |
| uart_rx_pin | in  | 1     | UART RX from USB-serial bridge       |
| led         | out | 16    | status LEDs, `led[i]` = board LED *i* |
| seg         | out | 7     | 7-segment cathodes a–g (`seg[0]` = a), active low (NAN-80) |
| dp          | out | 1     | decimal point, active low; always off |
| an          | out | 4     | digit anodes, active low; `an[0]` = rightmost digit |

Parameter: `MEM_INIT_FILE`, the program image baked into block RAM
(passed to `core`, §11).

**Contents (NAN-60 and NAN-70): the integrated core and NPU.**
- **Clock:** `clk_ext` (100 MHz) ÷ 4 → `clk_cpu` = **25 MHz**. An even
  divide gives a 50% duty cycle, which the core needs because block RAM uses
  both edges (§7). `fpga/constraints.xdc` declares it as a generated clock,
  so timing is checked at 25 MHz, with 20 ns per half-cycle.
- **Reset:** the center button asserts reset immediately; it releases
  through a 2-flop synchronizer on `clk_cpu`.
- **`core`** runs with `CLK_FREQ_HZ` = 25 MHz and `BAUD_RATE` = 115200. Its
  UART drives `uart_tx_pin`/`uart_rx_pin` directly.
- **`npu`** shares the CPU clock and reset. The core connects the NPU
  registers to MMIO and its operand and result memory requests to the
  shared-memory arbiter (§12).
- **LEDs:** `led[0]` blinks at about 1.49 Hz from the 100 MHz oscillator
  (the board clock is alive); `led[1]` is on while the core is out of reset;
  the rest are off.
- **7-segment display (NAN-80):** `seg7` shows the core's DISPLAY
  register (§8) as hex digits, scanning one digit at a time
  (`SCAN_BITS` = 17, about 190 Hz per digit at 25 MHz). Pins are in
  `fpga/constraints.xdc`.

`tb/fpga_top` simulates the 100 MHz board clock, reset button, CPU, NPU
and shared RAM. It samples `uart_tx_pin` at 115200 baud. Select `hello`
for the CPU UART check, `npu_driver` for a NumPy-checked multiply, or
`nan78` for the [compiler report comparison](compiler.md#nan-78-fpga-comparison).

**Board: Digilent Basys 3, AMD/Xilinx Artix-7 XC7A35T-1CPG236C** (NAN-48).
Toolchain: Vivado 2026.2 with the free, node-locked **Vivado Basic Tier**
license, which covers the 35T. Without a license, Vivado refuses to start
(Common 17-3969). Generate one on AMD's licensing site and load it with
Manage Licenses → Load License.

**First board build (NAN-60):** `RAMB36=16`, WNS +0.667 ns at 25 MHz, about
1.2k LUTs (5.6%), 0 DSPs. The board's UART output for `hello` matches the
simulation's 111 expected bytes exactly.

**With the NPU and display (NAN-80):** about 8.2k LUTs, WNS +0.049 ns at
25 MHz. This needs `build.tcl`'s timing-driven directives (default settings
gave −0.443 ns on the half-cycle fetch → data-port path).

**Build and run on the board:**
1. In WSL, build the program image: `make -C software/programs`. This
   writes `software/programs/build/hello.hex`.
2. With Vivado on PATH, build the bitstream: `bash fpga/build.sh`, or
   `bash fpga/build.sh <program>` for another image. You can also run
   `source fpga/build.tcl` in a Vivado Tcl shell from the repo root.
3. Check the line the build prints, `nanonpu: … RAMB36=<n> … WNS=<ns>`.
   Expect `RAMB36=16`, meaning main memory landed in block RAM (NAN-85),
   and `WNS ≥ 0`, meaning timing closed at 25 MHz. The full reports are in
   `fpga/build/utilization.rpt` and `fpga/build/timing.rpt`.
4. Open the board's COM port (the FTDI "USB Serial Port") in a serial
   terminal at 115200 baud, 8N1, with no flow control.
5. Program the board over USB-JTAG: `vivado -mode batch -source
   fpga/program.tcl`, or use Hardware Manager with `fpga/build/fpga_top.bit`.
   The core starts as soon as configuration finishes, and the terminal shows
   `hello.c`'s output, ending in `DONE`.
6. To run it again, press and release the center button. LED1 lights while
   the core is out of reset.

**Draw-a-digit demo (NAN-80):** build `nan80_draw` in WSL with
`python3 software/programs/build_nan80.py build`, check it on pyref with
`… verify`, then `bash fpga/build.sh nan80_draw` and program the board.
On the PC, run `python software/programs/draw_digit.py --port COM3` (the
board's serial port), draw a digit, and release the mouse. The board
classifies it with the NPU and on the CPU alone, shows the digit on the
rightmost 7-segment digit, and replies with both cycle counts. See
[`compiler.md`](compiler.md#nan-80-draw-a-digit-demo-and-benchmark).

| Resource | Basys 3 | nanonpu needs | Check |
|---|---|---|---|
| DSP48E1 slices | 90 | 64 for the 8×8 int8 MAC array (NAN-65, FR-09) | 26 slices of estimated headroom |
| Block RAM | 50 × 36 Kb (1,800 Kb ≈ 225 KiB) | 64 KiB main memory = 16 × 36 Kb blocks | ✅ ~32% used, room for NPU buffers |
| Distributed (LUT) RAM | ~400 Kb (~50 KiB) | 64 KiB with combinational reads | ❌ Doesn't fit, so memory Plan B (§7, NAN-85) |
| Oscillator | 100 MHz | CPU clock | CPU runs at 25 MHz (÷4) derived from it (§7) |
| User LEDs | 16 | `led[15:0]` | ✅ All 16 pinned in `fpga/constraints.xdc` |
| UART | USB-UART bridge on the programming micro-USB | `uart_tx_pin`/`uart_rx_pin` | ✅ No separate adapter |

Figures are from the Basys 3 reference manual and the 7-series datasheet
(DS180).

**UART bit period.** The formula is `round(CLK_FREQ_HZ / 115200)` clocks
per bit (§8). The UART modules compute it from the `CLK_FREQ_HZ` and
`BAUD_RATE` parameters, so no number is hardcoded. `mmio` runs on
`clk_cpu`, so `fpga_top` passes 25 MHz:

| `mmio` clock | Clocks per bit | Actual baud | Error |
|---|---|---|---|
| 100 MHz | 868 | 115,207 | +0.006% |
| 50 MHz (100 / 2) | 434 | 115,207 | +0.006% |
| 33.33 MHz (100 / 3) | 289 | 115,340 | +0.12% |
| **25 MHz (100 / 4, used)** | **217** | **115,207** | **+0.006%** |

NAN-63 recorded the old 16× divisor (54 at 100 MHz), which gave −3.12% at
25 MHz. NAN-60 dropped the 16× so the 25 MHz CPU clock prints reliably.

### NPU array sizing

NAN-65 selects **8 rows × 8 columns**, for 64 multiply-accumulate
(MAC) units. Each unit multiplies two signed int8 values and accumulates
into an int32 result. Budget one DSP48E1 per unit. A DSP48E1 supports a
25 × 18 signed multiply and a 48-bit accumulator, so both operations fit
in one slice. The array budgets 64 of 90 slices (about 71%), leaving 26
for other logic. A 4 × 4 array would budget 16 slices and provide 16 MAC
units. [Digilent Basys 3 board specs](https://digilent.com/shop/basys-3-artix-7-fpga-trainer-board-recommended-for-introductory-users/) ·
[AMD DSP48E1 user guide](https://docs.amd.com/v/u/en-US/ug479_7Series_DSP48E1)

The array computes up to 8 × 8 output elements per tile. Larger output
matrices use multiple tiles, and edge tiles use only their valid rows and
columns. The demo's single-image dense layers produce 1 × 16 and 1 × 10
outputs, so each layer uses two tiles and only one array row. Shared-memory
bandwidth and the number of active units affect actual speed. The 64-DSP
budget is a design estimate. NAN-67 implements the array, and Vivado
synthesis will show its mapped resource use.

## 10. Software side

`software/`

- `linker.ld` — memory layout, must match §8's address map.
- `startup.s` — sets `sp`, zeroes `.bss`, calls `main`.
- `elf2mem.sh <elf> <prefix>` writes `<prefix>.hex` (`objcopy -O verilog
  --verilog-data-width 4`: one word per line, `@` = word index) for
  `data_mem.INIT_FILE`, and `<prefix>.bin` (flat) for `pyref.py`. It accepts
  `riscv32-unknown-elf-`, `riscv64-unknown-elf-` or `riscv64-elf-` binutils.
  `linker.ld` keeps every section word-aligned, which the word-wide `.hex`
  depends on.
- `programs/` — hand-written test programs, built by `programs/Makefile`
  into `programs/build/<name>.{elf,hex,bin,dis}`. `rv32i_selftest.S` (bare
  metal, every RV32I instruction, signature at `0x8000`) and `hello.c` (C via
  `startup.s` + libgcc, prints over the UART) are what `tb/core` runs.
- `model/pyref.py` — RV32I software interpreter, logs every register write
  for diffing against RTL simulation traces. Must agree with §8's address
  map for any MMIO reads/writes it models.

## 11. Integrated core

`rtl/core.sv` · `tb/core`

| Port    | Dir | Width | Description |
|---------|-----|-------|-------------|
| clk     | in  | 1     | CPU clock |
| rst_n   | in  | 1     | active-low reset; `pc` ← `RESET_PC` |
| uart_tx | out | 1     | to `fpga_top.uart_tx_pin` |
| uart_rx | in  | 1     | from `fpga_top.uart_rx_pin` |
| npu_mem_valid | in | 1 | NPU memory request (§12); tie low with no NPU |
| npu_mem_write | in | 1 | 1 = word write, 0 = byte read |
| npu_mem_addr  | in | 32 | byte address in main memory |
| npu_mem_wdata | in | 32 | word to write |
| npu_mem_ready | out | 1 | request completes on the next rising edge |
| npu_mem_rdata | out | 8 | the addressed byte, for reads |

Parameters:
- `MEM_INIT_FILE` (passed to `data_mem.INIT_FILE`)
- `MEM_DEPTH_WORDS` (passed to `data_mem.DEPTH_WORDS`). The default 16384
  is the board's 64 KiB. `tb/arch_test` raises it to 4 MiB, because the
  official branch/jump tests pad their code past 64 KiB to reach far
  offsets.
- `CLK_FREQ_HZ` / `BAUD_RATE` (passed to `mmio`)

Single-cycle, one instruction per clock. On the rising edge, `pc` updates
and the fetch port latches the instruction at `pc_next`. In the first half,
`decoder` → `control` → `regfile` / `alu` / `branch_unit` work out the
instruction and the load/store address. On the falling edge, the data port
reads or writes. On the next rising edge, the register write commits. The
wiring the module contracts above don't already fix:

| Signal | Value |
|---|---|
| ALU operand A | `0` for `lui`, `pc` for `auipc`, else `rs1_data` |
| ALU operand B | `imm` if `alu_src_b`, else `rs2_data` |
| Load/store address | ALU result (`rs1 + imm`); store data is `rs2_data` |
| `branch_unit.is_jal` / `is_jalr` | `jump` and opcode = JAL / JALR |
| `pc_fetch` | `branch_target` and `jump_target` both = `branch_unit.target` |
| `data_mem` load/store port | through `mem_arbiter` (§12): the CPU's request, gated off when `mmio.hit`, or otherwise a waiting NPU request |
| Load value | `mmio.read_data` if `mmio.hit`, else `data_mem.read_data` |
| Writeback (`rd_data`) | `pc_plus4` if `jump`, else load value if `mem_to_reg`, else ALU result |

`fence` executes as a no-op, as does any non-RV32I encoding (§4).
`ecall`/`ebreak` are also no-ops for now. Programs end by spinning on a
jump-to-self, which `tb/core` detects. MMIO loads aren't sign-extended or
byte-selected, so use `lw` for MMIO registers (§8). Non-MMIO addresses
above 64 KiB wrap onto main memory.

## 12. CPU/NPU memory arbitration

`rtl/mem_arbiter.sv` (inside `core`) · `tb/mem_arbiter`, `tb/arbitration`
· NAN-69, PRD FR-12

The NPU has no memory of its own (PRD §3), so it shares `data_mem`'s single
load/store port with the CPU. The fetch port stays the CPU's alone.

**Rule: the CPU always wins; the NPU waits.**
- **Why the CPU must win:** it is single-cycle with no stall logic, so a
  load/store has to happen in the cycle it executes.
- **Why waiting is safe for the NPU:** its port is a valid/ready handshake.
  It holds the request steady until it sees `npu_mem_ready`.

In each cycle:

| CPU this cycle | NPU request | Port goes to | `npu_mem_ready` |
|---|---|---|---|
| load/store to main memory | any | CPU | 0 (NPU keeps waiting) |
| anything else (ALU, branch, jump, MMIO access, …) | valid | NPU | 1 |
| anything else | none | idle | 0 |

- **Timing (block RAM, §7):**
  - The decision is combinational in the first half of the cycle.
  - `data_mem` performs the winner's access on the falling edge.
  - An NPU read gets its byte (`F3_BYTE_U`) on `npu_mem_rdata` in the second
    half, and the NPU latches it on the next rising edge.
  - An NPU write (`F3_WORD`) commits on the falling edge, before the NPU
    sees ready.
- **What the CPU sees:** nothing changes. Same cycle count, same results.
  The NPU only ever uses cycles the CPU leaves free.
- **Progress:** the NPU gets the port on every non-memory instruction. A
  program spinning on `NPU_STATUS` uses MMIO loads, which leave main memory
  free, so polling never starves the NPU. Only a loop made of nothing but
  main-memory loads/stores could, and real loops always have branches.
- **Software contract** (unchanged from the NPU register rules, §8): don't
  write the NPU's inputs or read its output buffer until DONE. The arbiter
  orders accesses; it does not protect buffers.
- **Tested:** `tb/arbitration` runs the real NPU (9×5×11 matmul) while the
  core runs `software/programs/bus_stress.S` (dense loads/stores).
  - The NPU was refused 51 times and granted 299 times while the CPU ran.
  - The CPU's cycle count was identical to running alone, and its trace
    matched `pyref`.
  - The NPU's result matched `pyref`'s NPU model.

  Making the NPU win on purpose fails the test.
