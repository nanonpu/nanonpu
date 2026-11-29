// Data memory / load-store unit — see docs/interface_spec.md §7.
// This is "main memory": also services instruction fetch (instr_addr ->
// instr_data), since none of the ten tasks is a dedicated instruction
// memory. Both reads are combinational; mem_write is synchronous.
// funct3 values (F3_BYTE, F3_HALF, F3_WORD, F3_BYTE_U, F3_HALF_U) come
// from nanonpu_pkg.sv, shared with control.sv.
// TODO(week 1): implement byte/half/word access with sign/zero extension and byte enables.

import nanonpu_pkg::*;

module data_mem #(
    parameter int DEPTH_WORDS = 16384  // 64 KiB, matches MAIN_MEM_SIZE / software/linker.ld
) (
    input  logic        clk,
    input  logic [31:0] instr_addr,
    output logic [31:0] instr_data,
    input  logic [31:0] addr,
    input  logic [31:0] write_data,
    input  logic        mem_read,
    input  logic        mem_write,
    input  logic [2:0]  funct3,
    output logic [31:0] read_data
);

    logic [31:0] mem [DEPTH_WORDS];

    // TODO: instruction fetch read (word-aligned, no byte enables).
    assign instr_data = '0;

    // TODO: byte enables + sign/zero extension per funct3
    // (case (funct3) F3_BYTE, F3_HALF, F3_WORD, F3_BYTE_U, F3_HALF_U).
    assign read_data = '0;

endmodule
