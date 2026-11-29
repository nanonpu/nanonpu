// Data memory / load-store unit — see docs/interface_spec.md §7.
// This is "main memory": also services instruction fetch (instr_addr ->
// instr_data), since none of the ten tasks is a dedicated instruction
// memory. Both reads are combinational; mem_write is synchronous.
// funct3 values (F3_BYTE, F3_HALF, F3_WORD, F3_BYTE_U, F3_HALF_U) come
// from nanonpu_pkg.sv, shared with control.sv.
//
// This implements the combinational-read timing the spec documents today.
// NAN-85 will switch this to synchronous-read (BRAM) timing for the real
// board; that is a separate, later change.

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

    // Instruction fetch: always a full aligned word, no byte enables.
    assign instr_data = mem[instr_addr[WORD_IDX_W+1:2]];

    // Data read: combinational, sized/sign-extended per funct3, byte
    // position picked out of the addressed word by addr[1:0].
    logic [31:0] rd_word;
    logic [7:0]  rd_byte;
    logic [15:0] rd_half;

    assign rd_word = mem[addr[WORD_IDX_W+1:2]];
    assign rd_byte = addr[1:0] == 2'b00 ? rd_word[7:0]   :
                      addr[1:0] == 2'b01 ? rd_word[15:8]  :
                      addr[1:0] == 2'b10 ? rd_word[23:16] :
                                           rd_word[31:24];
    assign rd_half = addr[1] ? rd_word[31:16] : rd_word[15:0];

    always_comb begin
        unique case (funct3)
            F3_BYTE:   read_data = {{24{rd_byte[7]}}, rd_byte};
            F3_BYTE_U: read_data = {24'b0, rd_byte};
            F3_HALF:   read_data = {{16{rd_half[15]}}, rd_half};
            F3_HALF_U: read_data = {16'b0, rd_half};
            F3_WORD:   read_data = rd_word;
            default:   read_data = rd_word;
        endcase
    end

    // Data write: synchronous, byte enables derived from addr[1:0] + funct3
    // so an unaligned-width store only touches the bytes it owns.
    always_ff @(posedge clk) begin
        if (mem_write) begin
            unique case (funct3)
                F3_BYTE: begin
                    unique case (addr[1:0])
                        2'b00: mem[addr[WORD_IDX_W+1:2]][7:0]   <= write_data[7:0];
                        2'b01: mem[addr[WORD_IDX_W+1:2]][15:8]  <= write_data[7:0];
                        2'b10: mem[addr[WORD_IDX_W+1:2]][23:16] <= write_data[7:0];
                        2'b11: mem[addr[WORD_IDX_W+1:2]][31:24] <= write_data[7:0];
                    endcase
                end
                F3_HALF: begin
                    if (addr[1]) mem[addr[WORD_IDX_W+1:2]][31:16] <= write_data[15:0];
                    else         mem[addr[WORD_IDX_W+1:2]][15:0]  <= write_data[15:0];
                end
                default: mem[addr[WORD_IDX_W+1:2]] <= write_data; // F3_WORD
            endcase
        end
    end

endmodule
