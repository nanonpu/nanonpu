// Instruction decoder / immediate generator — see docs/interface_spec.md §3.
// Opcodes and instr_fmt_e come from nanonpu_pkg.sv, the shared contract
// with control.sv (which needs the same opcode values).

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

    always_comb begin
        unique case (opcode)
            OPCODE_OP:                        fmt = FMT_R;
            OPCODE_OP_IMM, OPCODE_LOAD,
            OPCODE_JALR:                      fmt = FMT_I;
            OPCODE_STORE:                     fmt = FMT_S;
            OPCODE_BRANCH:                    fmt = FMT_B;
            OPCODE_LUI, OPCODE_AUIPC:         fmt = FMT_U;
            OPCODE_JAL:                       fmt = FMT_J;
            default:                          fmt = FMT_R;
        endcase
    end

    // Each format packs its immediate bits from different instr positions;
    // the sign bit is always instr[31]. R-type has no immediate (imm is 0).
    always_comb begin
        unique case (fmt)
            FMT_I: imm = {{20{instr[31]}}, instr[31:20]};
            FMT_S: imm = {{20{instr[31]}}, instr[31:25], instr[11:7]};
            FMT_B: imm = {{19{instr[31]}}, instr[31], instr[7], instr[30:25], instr[11:8], 1'b0};
            FMT_U: imm = {instr[31:12], 12'b0};
            FMT_J: imm = {{11{instr[31]}}, instr[31], instr[19:12], instr[20], instr[30:21], 1'b0};
            default: imm = '0;
        endcase
    end

endmodule
