# NPU

Owner: Shorya. Covers `npu/`, `tb/npu/`. Binding register-interface
contract once locked: [`interface_spec.md`](interface_spec.md) §8 (NAN-64)
— this doc is the narrative "how it works and why," not the contract
itself.

## What's built right now

NAN-67 implements the standalone NPU and its register block. A valid
START freezes the configuration until the operation finishes. For each
output tile, the controller reads one column of A and one row of B at a
time. The 64 MAC units accumulate each column–row outer product in
parallel. After processing the shared dimension, the controller writes
only the valid output words. DONE becomes visible after the last write
is accepted. Invalid configurations report ERROR before any memory access.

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

- `npu/rtl/npu.sv` contains the MAC array and standalone controller.
- `tb/npu/` compares the RTL with `software/model/pyref.py`, guards
  operand and result addresses, and exercises stalls and partial tiles.
  Run `make -C tb/npu` with cocotb and Verilator installed.
- `software/programs/npu_driver.S` runs a known signed matrix multiply
  through the NPU registers and sends the result over UART.

## NAN-68 driver validation

1. Build the RV32I image with
   `make -C software/programs build/npu_driver.hex`.
2. With NumPy installed, run
   `python software/programs/check_npu_driver.py --image software/programs/build/npu_driver.bin`
   to execute the binary in the Python model and compare its UART output.
3. Run `make -C tb/npu driver` with NumPy available to cocotb. This runs
   the same binary with the Python CPU driving the real NPU RTL ports.
4. Run `make -C tb/fpga_top PROGRAM=npu_driver` for the integrated RTL
   simulation. It runs the assembly driver on the CPU RTL and checks the
   real UART TX signal against NumPy.
5. Build the Basys 3 bitstream with `bash fpga/build.sh npu_driver`,
   program the board, and capture raw UART bytes at 115200 baud, 8N1,
   from reset. Verify the capture with
   `python software/programs/check_npu_driver.py --uart capture.bin`.

The UART response starts with one status byte. Zero means success and is
followed by four little-endian signed int32 words in row-major order.
One means the NPU rejected the request. Two means the driver timed out.

## Gotchas

- The Basys 3 top enables the NPU's MMIO window and connects its register
  and memory ports. CPU-only builds of the core leave the window disabled.
  The memory arbiter gives the CPU priority for RAM loads and stores.
  Polling NPU status goes through MMIO, leaving the RAM data port free
  for the accelerator.
- NAN-70 connects the standalone ports to the system. `reg_offset` is the
  byte offset within the NPU register window. A memory transfer completes
  on a rising edge with `mem_valid` and `mem_ready` both high. For reads,
  return the addressed byte on that edge. For writes, `mem_ready` means
  the 32-bit result word has been committed. The request stays stable
  while waiting.
- **Memory side is ready to connect (NAN-69).** Wire the NPU's `mem_*`
  ports straight to `core`'s `npu_mem_*` ports. `mem_arbiter` inside the
  core shares main memory: the CPU always wins and the NPU waits for a free
  cycle (`interface_spec.md` §12). `tb/arbitration/arb_top.sv` is a working
  example of that wiring, tested under contention. What's left for NAN-70 is
  the register side (`mmio.hit` + decode for the `0x1000_2000` window) and
  `fpga_top`.
