// Instruction decoder / immediate generator — see docs/interface_spec.md §3.
// Opcodes and instr_fmt_e come from nanonpu_pkg.sv, the shared contract
// with control.sv (which needs the same opcode values).
// TODO(week 1): build sign-extended immediates for I/S/B/U/J, and select
// fmt (and therefore imm) from opcode.

import nanonpu_pkg::*;

module decoder (
    input  logic [31:0] instr,
    output logic [6:0]  opcode,
    output logic [4:0]  rd,
    output logic [2:0]  funct3,
    output logic [4:0]  rs1,
    output logic [4:0]  rs2,
    output logic [6:0]  funct7,
    output logic [31:0] imm,
    output instr_fmt_e  fmt
);

    assign opcode = instr[6:0];
    assign rd     = instr[11:7];
    assign funct3 = instr[14:12];
    assign rs1    = instr[19:15];
    assign rs2    = instr[24:20];
    assign funct7 = instr[31:25];

    // TODO: select fmt from opcode (OPCODE_OP_IMM -> FMT_I, OPCODE_STORE -> FMT_S, ...).
    assign fmt = FMT_R;

    // TODO: assemble + sign-extend the immediate per fmt.
    assign imm = '0;

endmodule
