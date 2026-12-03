# NPU RTL

[`rtl/npu.sv`](rtl/npu.sv) implements the 8 × 8 signed int8
multiply-accumulate array and its control registers.
[`fpga_top.sv`](../rtl/fpga_top.sv) connects it to the CPU's
memory-mapped I/O and shared-memory arbiter.

See the [locked register contract](../docs/interface_spec.md#npu-registers),
the [NPU architecture and validation guide](../docs/npu.md), and the
[standalone simulation tests](../tb/npu/).
