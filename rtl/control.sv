// Control unit — see docs/interface_spec.md §4 for the port table and the
// per-instruction control table. Opcodes, funct3 values and alu_op_e come
// from nanonpu_pkg.sv.
//
// Any encoding not in the RV32I table (unknown opcode, reserved funct3, or a
// funct7 RV32I doesn't define, e.g. the M extension's 0000001) drives every
// output to its default (all low, alu_op = ALU_ADD): no register, memory or
// PC side effects.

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

    localparam logic [6:0] F7_BASE = 7'b0000000;
    localparam logic [6:0] F7_ALT  = 7'b0100000; // sub, sra, srai

    logic legal;

    always_comb begin
        legal      = 1'b1;
        alu_op     = ALU_ADD;
        alu_src_b  = 1'b0;
        mem_read   = 1'b0;
        mem_write  = 1'b0;
        reg_write  = 1'b0;
        mem_to_reg = 1'b0;
        branch     = 1'b0;
        jump       = 1'b0;

        case (opcode)
            OPCODE_OP: begin
                reg_write = 1'b1;
                case ({funct7, funct3})
                    {F7_BASE, 3'b000}: alu_op = ALU_ADD;
                    {F7_ALT,  3'b000}: alu_op = ALU_SUB;
                    {F7_BASE, 3'b001}: alu_op = ALU_SLL;
                    {F7_BASE, 3'b010}: alu_op = ALU_SLT;
                    {F7_BASE, 3'b011}: alu_op = ALU_SLTU;
                    {F7_BASE, 3'b100}: alu_op = ALU_XOR;
                    {F7_BASE, 3'b101}: alu_op = ALU_SRL;
                    {F7_ALT,  3'b101}: alu_op = ALU_SRA;
                    {F7_BASE, 3'b110}: alu_op = ALU_OR;
                    {F7_BASE, 3'b111}: alu_op = ALU_AND;
                    default:           legal  = 1'b0;
                endcase
            end

            OPCODE_OP_IMM: begin
                alu_src_b = 1'b1;
                reg_write = 1'b1;
                case (funct3)
                    3'b000: alu_op = ALU_ADD;
                    3'b010: alu_op = ALU_SLT;
                    3'b011: alu_op = ALU_SLTU;
                    3'b100: alu_op = ALU_XOR;
                    3'b110: alu_op = ALU_OR;
                    3'b111: alu_op = ALU_AND;
                    3'b001: begin
                        alu_op = ALU_SLL;
                        if (funct7 != F7_BASE) legal = 1'b0;
                    end
                    default: begin // 3'b101
                        if (funct7 == F7_BASE)     alu_op = ALU_SRL;
                        else if (funct7 == F7_ALT) alu_op = ALU_SRA;
                        else                       legal  = 1'b0;
                    end
                endcase
            end

            OPCODE_LOAD: begin
                alu_src_b  = 1'b1;
                mem_read   = 1'b1;
                reg_write  = 1'b1;
                mem_to_reg = 1'b1;
                case (funct3)
                    F3_BYTE, F3_HALF, F3_WORD, F3_BYTE_U, F3_HALF_U: ;
                    default: legal = 1'b0;
                endcase
            end

            OPCODE_STORE: begin
                alu_src_b = 1'b1;
                mem_write = 1'b1;
                case (funct3)
                    F3_BYTE, F3_HALF, F3_WORD: ;
                    default: legal = 1'b0;
                endcase
            end

            OPCODE_BRANCH: begin
                alu_op = ALU_SUB;
                branch = 1'b1;
                case (funct3)
                    F3_BEQ, F3_BNE, F3_BLT, F3_BGE, F3_BLTU, F3_BGEU: ;
                    default: legal = 1'b0;
                endcase
            end

            OPCODE_JAL: begin
                reg_write = 1'b1;
                jump      = 1'b1;
            end

            OPCODE_JALR: begin
                alu_src_b = 1'b1;
                reg_write = 1'b1;
                jump      = 1'b1;
                if (funct3 != 3'b000) legal = 1'b0;
            end

            OPCODE_LUI, OPCODE_AUIPC: begin
                alu_src_b = 1'b1;
                reg_write = 1'b1;
            end

            default: legal = 1'b0;
        endcase

        if (!legal) begin
            alu_op     = ALU_ADD;
            alu_src_b  = 1'b0;
            mem_read   = 1'b0;
            mem_write  = 1'b0;
            reg_write  = 1'b0;
            mem_to_reg = 1'b0;
            branch     = 1'b0;
            jump       = 1'b0;
        end
    end

endmodule
