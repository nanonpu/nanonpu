// CPU/NPU shared-memory arbitration (NAN-69, PRD FR-12) — see
// docs/interface_spec.md §12.
//
// data_mem has one load/store port (the fetch port is the CPU's alone). Both
// the CPU and the NPU want it. The rule is: the CPU always wins and the NPU
// waits.
//   - The CPU is single-cycle and has no way to stall, so its load/store
//     must happen in the cycle it executes.
//   - The NPU's port is a valid/ready handshake (docs/npu.md): it holds its
//     request until it sees ready, so waiting costs it nothing but time.
// Each cycle, a CPU load/store to main memory takes the port. Otherwise a
// pending NPU request gets it, and npu_ready tells the NPU its access
// completes on the next rising edge. Every instruction that isn't a
// main-memory load/store (ALU ops, branches, MMIO accesses such as polling
// NPU_STATUS) leaves the port free for the NPU.
//
// Purely combinational. The decision is made in the first half of the cycle
// (the CPU's request comes from decode + ALU) and data_mem performs the
// access on the falling edge (§7), so:
//   - NPU read:  the byte is on npu_rdata in the second half, and the NPU
//                latches it on the next rising edge (valid && ready).
//   - NPU write: the word is committed on the falling edge, before the NPU
//                sees ready on the next rising edge.

import nanonpu_pkg::*;

module mem_arbiter (
    // CPU side: the core's load/store, already gated off for MMIO addresses.
    input  logic        cpu_read,
    input  logic        cpu_write,
    input  logic [31:0] cpu_addr,
    input  logic [31:0] cpu_wdata,
    input  logic [2:0]  cpu_funct3,
    output logic [31:0] cpu_rdata,

    // NPU side: NAN-67's memory port (byte reads, 32-bit word writes).
    input  logic        npu_valid,
    input  logic        npu_write,
    input  logic [31:0] npu_addr,
    input  logic [31:0] npu_wdata,
    output logic        npu_ready,
    output logic [7:0]  npu_rdata,

    // data_mem's load/store port.
    output logic        mem_read,
    output logic        mem_write,
    output logic [31:0] mem_addr,
    output logic [31:0] mem_wdata,
    output logic [2:0]  mem_funct3,
    input  logic [31:0] mem_rdata
);

    logic cpu_access, npu_grant;

    assign cpu_access = cpu_read || cpu_write;
    assign npu_grant  = npu_valid && !cpu_access;
    assign npu_ready  = npu_grant;

    always_comb begin
        if (npu_grant) begin
            mem_read   = !npu_write;
            mem_write  = npu_write;
            mem_addr   = npu_addr;
            mem_wdata  = npu_wdata;
            mem_funct3 = npu_write ? F3_WORD : F3_BYTE_U;
        end else begin
            mem_read   = cpu_read;
            mem_write  = cpu_write;
            mem_addr   = cpu_addr;
            mem_wdata  = cpu_wdata;
            mem_funct3 = cpu_funct3;
        end
    end

    assign cpu_rdata = mem_rdata;
    assign npu_rdata = mem_rdata[7:0];    // F3_BYTE_U: the addressed byte, zero-extended

endmodule
