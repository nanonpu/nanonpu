// Data memory / load-store unit — see docs/interface_spec.md §7.
// This is "main memory": it also services instruction fetch, since none of
// the ten tasks is a dedicated instruction memory. funct3 values
// (F3_BYTE ... F3_HALF_U) come from nanonpu_pkg.sv.
//
// Synchronous-read dual-port block RAM (memory Plan B, NAN-85). On the
// Basys 3, 64 KiB only fits in BRAM, and BRAM reads are clocked:
//   - Fetch port: registered on the RISING edge from instr_addr, which the
//     core drives with pc_fetch.pc_next. instr_data then holds the word at
//     pc for the whole cycle.
//   - Data port: reads and writes on the FALLING edge (mid-cycle). The
//     first half-cycle computes addr; the registered word is valid in the
//     second half, in time for the regfile write on the next rising edge.
// Written in Vivado's byte-write true-dual-port RAM template (one
// write-enable per byte lane, read-first) so it infers RAMB36, not LUT RAM.

import nanonpu_pkg::*;

module data_mem #(
    parameter int    DEPTH_WORDS = 16384, // 64 KiB, matches MAIN_MEM_SIZE / software/linker.ld
    parameter        INIT_FILE   = ""     // optional $readmemh image (software/elf2mem.sh .hex)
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

    localparam int WORD_IDX_W = $clog2(DEPTH_WORDS);

    logic [31:0] mem [DEPTH_WORDS];

    // Program/data image loaded at time 0 (simulation and FPGA bitstream).
    // Words the image doesn't cover start as zero, not X.
    initial begin
        for (int i = 0; i < DEPTH_WORDS; i++) mem[i] = '0;
        if (INIT_FILE != "") $readmemh(INIT_FILE, mem);
    end

    logic [WORD_IDX_W-1:0] fetch_idx, data_idx;
    assign fetch_idx = instr_addr[WORD_IDX_W+1:2];
    assign data_idx  = addr[WORD_IDX_W+1:2];

    // ---- Port A: instruction fetch, full aligned word, rising edge --------
    always_ff @(posedge clk) begin
        instr_data <= mem[fetch_idx];
    end

    // ---- Port B: load/store, falling edge ----------------------------------
    // Byte enables and lane-replicated store data from addr[1:0] + funct3,
    // so a byte/half store only touches the bytes it owns.
    logic [3:0]  byte_we;
    logic [31:0] lane_data;

    always_comb begin
        unique case (funct3)
            F3_BYTE: begin
                byte_we   = 4'b0001 << addr[1:0];
                lane_data = {4{write_data[7:0]}};
            end
            F3_HALF: begin
                byte_we   = addr[1] ? 4'b1100 : 4'b0011;
                lane_data = {2{write_data[15:0]}};
            end
            default: begin                          // F3_WORD
                byte_we   = 4'b1111;
                lane_data = write_data;
            end
        endcase
    end

    logic [31:0] rd_word;

    always_ff @(negedge clk) begin
        if (mem_write) begin
            for (int i = 0; i < 4; i++) begin
                if (byte_we[i]) mem[data_idx][8*i +: 8] <= lane_data[8*i +: 8];
            end
        end
        rd_word <= mem[data_idx];                   // read-first
    end

    // Size and sign/zero extension of the registered word. addr and funct3
    // hold for the whole cycle, so this settles in the second half.
    logic [7:0]  rd_byte;
    logic [15:0] rd_half;

    assign rd_byte = rd_word[8*addr[1:0] +: 8];
    assign rd_half = addr[1] ? rd_word[31:16] : rd_word[15:0];

    always_comb begin
        unique case (funct3)
            F3_BYTE:   read_data = {{24{rd_byte[7]}}, rd_byte};
            F3_BYTE_U: read_data = {24'b0, rd_byte};
            F3_HALF:   read_data = {{16{rd_half[15]}}, rd_half};
            F3_HALF_U: read_data = {16'b0, rd_half};
            default:   read_data = rd_word;         // F3_WORD
        endcase
    end

endmodule
