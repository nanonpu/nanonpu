# nanonpu

nanonpu is a small RV32I CPU, an int8 neural processing unit (NPU), and a
compiler for a quantized PyTorch digit classifier. The CPU and NPU are
wired together in the Digilent Basys 3 FPGA top level.

## How the system fits together

1. The compiler reads the quantized model and emits LLVM IR. LLVM and the
   RISC-V toolchain turn that into a program the CPU can run from FPGA RAM.
2. The CPU runs the program and uses memory-mapped NPU registers to pass
   matrix addresses and sizes, start a multiply, and read its status.
3. The NPU's 8 × 8 multiply-accumulate array reads signed int8 inputs from
   shared RAM and writes signed int32 results back. The arbiter gives the
   CPU priority when both need the RAM data port.
4. The CPU reads the results and sends the program's output to a laptop
   over USB serial.

## Run or validate

- [NPU driver and board bring-up](docs/npu.md#nan-68-driver-validation)
  runs a known matrix multiply and checks the result against NumPy.
- [Compiler-to-FPGA comparison](docs/compiler.md#nan-78-fpga-comparison)
  uses the same compiler-generated program in the Python model and on
  the FPGA, then compares the serial report byte-for-byte.
- [PRD](docs/prd.md) describes scope and milestones.
- [Interface spec](docs/interface_spec.md) defines the hardware and
  [locked NPU registers](docs/interface_spec.md#npu-registers).
