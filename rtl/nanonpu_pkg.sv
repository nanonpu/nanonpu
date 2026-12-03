// nanonpu_pkg — the single code-level interface contract.
//
// Every module's shared encodings (ALU op selects, RV32I opcodes/funct3
// values, the MMIO address map) live here ONCE. Any task can be built in
// parallel against this file without waiting on another task's module to
// exist, and no two modules can silently disagree on an encoding because
// they all `import nanonpu_pkg::*;` instead of hardcoding their own.
//
// See docs/interface_spec.md for the human-readable version of this
// contract (port tables, timing, test plans per module).
//
// Status: locked (NAN-63), together with docs/interface_spec.md. Any change
// edits both files in the same PR.

package nanonpu_pkg;

    // ------------------------------------------------------------------
    // ALU op select — shared by rtl/alu.sv and rtl/control.sv.
    // ------------------------------------------------------------------
    typedef enum logic [3:0] {
        ALU_ADD  = 4'h0,
        ALU_SUB  = 4'h1,
        ALU_AND  = 4'h2,
        ALU_OR   = 4'h3,    
        ALU_XOR  = 4'h4,
        ALU_SLT  = 4'h5,
        ALU_SLTU = 4'h6,
        ALU_SLL  = 4'h7,
        ALU_SRL  = 4'h8,
        ALU_SRA  = 4'h9
    } alu_op_e;

    // ------------------------------------------------------------------
    // RV32I opcodes (instr[6:0]) — shared by rtl/decoder.sv and rtl/control.sv.
    // ------------------------------------------------------------------
    localparam logic [6:0] OPCODE_OP_IMM = 7'b0010011; // addi, slti, ...
    localparam logic [6:0] OPCODE_OP     = 7'b0110011; // add, sub, ...
    localparam logic [6:0] OPCODE_LOAD   = 7'b0000011; // lb, lh, lw, lbu, lhu
    localparam logic [6:0] OPCODE_STORE  = 7'b0100011; // sb, sh, sw
    localparam logic [6:0] OPCODE_BRANCH = 7'b1100011; // beq, bne, blt, ...
    localparam logic [6:0] OPCODE_JAL    = 7'b1101111;
    localparam logic [6:0] OPCODE_JALR   = 7'b1100111;
    localparam logic [6:0] OPCODE_LUI    = 7'b0110111;
    localparam logic [6:0] OPCODE_AUIPC  = 7'b0010111;

    // ------------------------------------------------------------------
    // funct3 encodings, grouped by opcode — shared by rtl/branch_unit.sv,
    // rtl/data_mem.sv and rtl/control.sv.
    // ------------------------------------------------------------------
    // OPCODE_BRANCH
    localparam logic [2:0] F3_BEQ  = 3'b000;
    localparam logic [2:0] F3_BNE  = 3'b001;
    localparam logic [2:0] F3_BLT  = 3'b100;
    localparam logic [2:0] F3_BGE  = 3'b101;
    localparam logic [2:0] F3_BLTU = 3'b110;
    localparam logic [2:0] F3_BGEU = 3'b111;

    // OPCODE_LOAD / OPCODE_STORE
    localparam logic [2:0] F3_BYTE      = 3'b000; // lb / sb
    localparam logic [2:0] F3_HALF      = 3'b001; // lh / sh
    localparam logic [2:0] F3_WORD      = 3'b010; // lw / sw
    localparam logic [2:0] F3_BYTE_U    = 3'b100; // lbu
    localparam logic [2:0] F3_HALF_U    = 3'b101; // lhu

    // ------------------------------------------------------------------
    // Instruction format, for the immediate generator — shared by
    // rtl/decoder.sv and rtl/control.sv.
    // ------------------------------------------------------------------
    typedef enum logic [2:0] {
        FMT_R,
        FMT_I,
        FMT_S,
        FMT_B,
        FMT_U,
        FMT_J
    } instr_fmt_e;

    // ------------------------------------------------------------------
    // MMIO address map — shared by rtl/mmio.sv, the linker script
    // (software/linker.ld) and the Python reference model.
    // Keep this in sync with docs/interface_spec.md §8 (MMIO).
    // ------------------------------------------------------------------
    localparam logic [31:0] MAIN_MEM_BASE        = 32'h0000_0000;
    localparam logic [31:0] MAIN_MEM_SIZE        = 32'h0001_0000; // 64 KiB, 16384 words
    localparam logic [31:0] MMIO_UART_BASE       = 32'h1000_0000;
    localparam logic [31:0] MMIO_UART_SIZE       = 32'h0000_0010;
    localparam logic [31:0] MMIO_CYCLE_CNT_BASE  = 32'h1000_1000;
    localparam logic [31:0] MMIO_CYCLE_CNT_SIZE  = 32'h0000_0008;
    localparam logic [31:0] MMIO_NPU_BASE        = 32'h1000_2000; // NAN-64 register block
    localparam logic [31:0] MMIO_NPU_SIZE        = 32'h0000_0020; // 8 word registers
    localparam logic [31:0] MMIO_DISPLAY_BASE    = 32'h1000_3000; // NAN-80 7-segment display
    localparam logic [31:0] MMIO_DISPLAY_SIZE    = 32'h0000_0004; // 1 word register

    localparam logic [31:0] RESET_PC             = 32'h0000_0000;

endpackage : nanonpu_pkg
