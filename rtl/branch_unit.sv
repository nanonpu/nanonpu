// Branch unit — see docs/interface_spec.md §6 for the port table and timing.
// funct3 values (F3_BEQ, F3_BNE, ...) come from nanonpu_pkg.sv, shared with
// control.sv so both agree on which funct3 means which branch.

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

    // Condition result, meaningful only when is_branch (0 otherwise, per spec).
    always_comb begin
        if (!is_branch) begin
            branch_taken = 1'b0;
        end else begin
            unique case (funct3)
                F3_BEQ:  branch_taken = (rs1_data == rs2_data);
                F3_BNE:  branch_taken = (rs1_data != rs2_data);
                F3_BLT:  branch_taken = ($signed(rs1_data) <  $signed(rs2_data));
                F3_BGE:  branch_taken = ($signed(rs1_data) >= $signed(rs2_data));
                F3_BLTU: branch_taken = (rs1_data <  rs2_data);
                F3_BGEU: branch_taken = (rs1_data >= rs2_data);
                default: branch_taken = 1'b0;
            endcase
        end
    end

    // Target = pc + imm for branch/jal; (rs1_data + imm) with the low bit
    // cleared for jalr (jalr's target is never required to be 2-byte
    // aligned by its own arithmetic, so the low bit is explicitly dropped).
    assign target = is_jalr ? ((rs1_data + imm) & ~32'd1) : (pc + imm);

endmodule
