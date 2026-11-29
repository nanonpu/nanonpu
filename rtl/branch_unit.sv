// Branch unit — see docs/interface_spec.md §6 for the port table and timing.
// funct3 values (F3_BEQ, F3_BNE, ...) come from nanonpu_pkg.sv, shared with
// control.sv so both agree on which funct3 means which branch.
// TODO(week 1): implement beq/bne/blt/bge/bltu/bgeu comparators and target adders.

import nanonpu_pkg::*;

module branch_unit (
    input  logic [31:0] rs1_data,
    input  logic [31:0] rs2_data,
    input  logic [2:0]  funct3,
    input  logic [31:0] pc,
    input  logic [31:0] imm,
    input  logic        is_branch,
    input  logic        is_jal,
    input  logic        is_jalr,
    output logic        branch_taken,
    output logic [31:0] target
);

    // TODO: implement the six comparators (case (funct3) F3_BEQ: ... F3_BGEU: ...)
    // and select target per is_branch/is_jal/is_jalr.
    assign branch_taken = 1'b0;
    assign target        = pc + imm;

endmodule
