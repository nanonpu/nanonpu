// Single-cycle RV32I core — the ten modules from docs/interface_spec.md
// §1–§8 wired into one datapath. See docs/interface_spec.md §11 for the
// wiring this file adds on top of the module contracts, and docs/cpu.md for
// why.
//
// One instruction per clock, split by the block-RAM memory (NAN-85):
//   rising edge   pc <- pc_next, and the BRAM fetch port latches pc_next, so
//                 instr is the word at pc for the whole cycle
//   first half    decode, register read, ALU computes the load/store address
//   falling edge  the BRAM data port reads or writes that address
//   second half   the loaded value settles into the writeback mux
//   next rising   the register write commits and pc moves on

import nanonpu_pkg::*;

module core #(
    parameter        MEM_INIT_FILE = "",          // $readmemh image from software/elf2mem.sh
    parameter int    MEM_DEPTH_WORDS = 16384,     // 64 KiB on the board; tb/arch_test raises it
    parameter int    CLK_FREQ_HZ   = 100_000_000,
    parameter int    BAUD_RATE     = 115_200,
    parameter bit    ENABLE_NPU    = 1'b0
) (
    input  logic        clk,
    input  logic        rst_n,
    output logic        uart_tx,
    input  logic        uart_rx,
    output logic [19:0] display,        // MMIO DISPLAY register (NAN-80)

    // NPU memory port (NAN-69): the NPU shares data_mem through mem_arbiter.
    // Tie npu_mem_valid low when no NPU is attached.
    input  logic        npu_mem_valid,
    input  logic        npu_mem_write,
    input  logic [31:0] npu_mem_addr,
    input  logic [31:0] npu_mem_wdata,
    output logic        npu_mem_ready,
    output logic [7:0]  npu_mem_rdata,

    output logic [4:0]  npu_reg_offset,
    output logic        npu_reg_write,
    output logic [31:0] npu_reg_wdata,
    input  logic [31:0] npu_reg_rdata
);

    // ---- Fetch -----------------------------------------------------------
    logic [31:0] pc, pc_plus4, pc_next, instr;
    logic        branch_taken;
    logic [31:0] target;

    // ---- Decode ----------------------------------------------------------
    logic [6:0]  opcode, funct7;
    logic [4:0]  rd, rs1, rs2;
    logic [2:0]  funct3;
    logic [31:0] imm;
    instr_fmt_e  fmt;

    alu_op_e alu_op;
    logic    alu_src_b, mem_read, mem_write, reg_write, mem_to_reg, branch, jump;

    // ---- Execute / memory / writeback -----------------------------------
    logic [31:0] rs1_data, rs2_data;
    logic [31:0] alu_a, alu_b, alu_result;
    logic        alu_zero;
    logic        is_jal, is_jalr;
    logic        mmio_hit;
    logic [31:0] mem_rdata, mmio_rdata, load_data, wb_data;

    pc_fetch u_pc (
        .clk           (clk),
        .rst_n         (rst_n),
        .branch_taken  (branch_taken),
        .branch_target (target),
        .jump_taken    (jump),
        .jump_target   (target),
        .pc            (pc),
        .pc_plus4      (pc_plus4),
        .pc_next       (pc_next)
    );

    decoder u_dec (
        .instr  (instr),
        .opcode (opcode),
        .rd     (rd),
        .funct3 (funct3),
        .rs1    (rs1),
        .rs2    (rs2),
        .funct7 (funct7),
        .imm    (imm),
        .fmt    (fmt)
    );

    control u_ctrl (
        .opcode     (opcode),
        .funct3     (funct3),
        .funct7     (funct7),
        .alu_op     (alu_op),
        .alu_src_b  (alu_src_b),
        .mem_read   (mem_read),
        .mem_write  (mem_write),
        .reg_write  (reg_write),
        .mem_to_reg (mem_to_reg),
        .branch     (branch),
        .jump       (jump)
    );

    regfile u_rf (
        .clk      (clk),
        .rs1_addr (rs1),
        .rs2_addr (rs2),
        .rs1_data (rs1_data),
        .rs2_data (rs2_data),
        .rd_addr  (rd),
        .rd_data  (wb_data),
        .rd_we    (reg_write)
    );

    // Operand A: rs1 normally, 0 for lui (rd = imm), pc for auipc (rd = pc + imm).
    always_comb begin
        unique case (opcode)
            OPCODE_LUI:   alu_a = 32'd0;
            OPCODE_AUIPC: alu_a = pc;
            default:      alu_a = rs1_data;
        endcase
    end
    assign alu_b = alu_src_b ? imm : rs2_data;

    alu u_alu (
        .a      (alu_a),
        .b      (alu_b),
        .alu_op (alu_op),
        .result (alu_result),
        .zero   (alu_zero)
    );

    // `jump` covers both jal and jalr; the branch unit needs them apart.
    assign is_jal  = jump && (opcode == OPCODE_JAL);
    assign is_jalr = jump && (opcode == OPCODE_JALR);

    branch_unit u_br (
        .rs1_data     (rs1_data),
        .rs2_data     (rs2_data),
        .funct3       (funct3),
        .pc           (pc),
        .imm          (imm),
        .is_branch    (branch),
        .is_jal       (is_jal),
        .is_jalr      (is_jalr),
        .branch_taken (branch_taken),
        .target       (target)
    );

    // Main memory gets every load/store that isn't MMIO. The address is the
    // ALU result (rs1 + imm); store data is rs2, and data_mem picks the byte
    // lanes from addr[1:0] + funct3. mem_arbiter shares that one data port
    // with the NPU: the CPU always wins, the NPU waits (§12).
    logic        dm_read, dm_write;
    logic [31:0] dm_addr, dm_wdata, dm_rdata;
    logic [2:0]  dm_funct3;

    mem_arbiter u_arb (
        .cpu_read   (mem_read  && !mmio_hit),
        .cpu_write  (mem_write && !mmio_hit),
        .cpu_addr   (alu_result),
        .cpu_wdata  (rs2_data),
        .cpu_funct3 (funct3),
        .cpu_rdata  (mem_rdata),
        .npu_valid  (npu_mem_valid),
        .npu_write  (npu_mem_write),
        .npu_addr   (npu_mem_addr),
        .npu_wdata  (npu_mem_wdata),
        .npu_ready  (npu_mem_ready),
        .npu_rdata  (npu_mem_rdata),
        .mem_read   (dm_read),
        .mem_write  (dm_write),
        .mem_addr   (dm_addr),
        .mem_wdata  (dm_wdata),
        .mem_funct3 (dm_funct3),
        .mem_rdata  (dm_rdata)
    );

    data_mem #(.DEPTH_WORDS(MEM_DEPTH_WORDS), .INIT_FILE(MEM_INIT_FILE)) u_mem (
        .clk        (clk),
        .instr_addr (pc_next),    // BRAM fetch latches the next PC on the rising edge
        .instr_data (instr),
        .addr       (dm_addr),
        .write_data (dm_wdata),
        .mem_read   (dm_read),
        .mem_write  (dm_write),
        .funct3     (dm_funct3),
        .read_data  (dm_rdata)
    );

    logic npu_store;
    assign npu_reg_write = npu_store && (funct3 == F3_WORD);
    assign npu_reg_wdata = rs2_data;

    mmio #(.CLK_FREQ_HZ(CLK_FREQ_HZ), .BAUD_RATE(BAUD_RATE), .ENABLE_NPU(ENABLE_NPU)) u_mmio (
        .clk        (clk),
        .rst_n      (rst_n),
        .addr       (alu_result),
        .write_data (rs2_data),
        .mem_read   (mem_read),
        .mem_write  (mem_write),
        .read_data  (mmio_rdata),
        .hit        (mmio_hit),
        .npu_reg_offset (npu_reg_offset),
        .npu_reg_write  (npu_store),
        .npu_reg_rdata  (npu_reg_rdata),
        .uart_tx    (uart_tx),
        .uart_rx    (uart_rx),
        .display    (display)
    );

    // Writeback: pc+4 for jal/jalr (the link address), the loaded value for
    // loads, the ALU result for everything else.
    assign load_data = mmio_hit ? mmio_rdata : mem_rdata;

    always_comb begin
        if (jump)            wb_data = pc_plus4;
        else if (mem_to_reg) wb_data = load_data;
        else                 wb_data = alu_result;
    end

endmodule
