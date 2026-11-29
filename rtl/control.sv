// Control unit — see docs/interface_spec.md §4 for the port table and timing.
// Opcodes and alu_op_e come from nanonpu_pkg.sv, the shared contract with
// alu.sv and decoder.sv — build this module's table against that file.
// TODO(week 1): build the control table for every RV32I instruction.

import nanonpu_pkg::*;

module control (
    input  logic [6:0] opcode,
    input  logic [2:0] funct3,
    input  logic [6:0] funct7,
    output alu_op_e    alu_op,
    output logic       alu_src_b,
    output logic       mem_read,
    output logic       mem_write,
    output logic       reg_write,
    output logic       mem_to_reg,
    output logic       branch,
    output logic       jump
);

    // TODO: replace with the per-instruction control table from the spec.
    // e.g. case (opcode) OPCODE_OP_IMM: begin alu_src_b = 1'b1; reg_write = 1'b1; ... end
    always_comb begin
        alu_op     = ALU_ADD;
        alu_src_b  = 1'b0;
        mem_read   = 1'b0;
        mem_write  = 1'b0;
        reg_write  = 1'b0;
        mem_to_reg = 1'b0;
        branch     = 1'b0;
        jump       = 1'b0;
    end

endmodule
