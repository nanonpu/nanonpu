// Memory-mapped I/O: address decode routing to memory, UART, and cycle counter.
// Address map (MMIO_UART_BASE, MMIO_CYCLE_CNT_BASE, ...) is defined once in
// nanonpu_pkg.sv — see docs/interface_spec.md §8 for the full map, and keep
// software/linker.ld and software/model/pyref.py in sync with it.
// TODO(week 1): implement the decode + mux.

import nanonpu_pkg::*;

module mmio (
    input  logic        clk,
    input  logic        rst_n,
    input  logic [31:0] addr,
    input  logic [31:0] write_data,
    input  logic        mem_read,
    input  logic        mem_write,
    output logic [31:0] read_data
);

    // TODO: decode addr into {main memory, uart, cycle counter} and mux reads
    // using MMIO_UART_BASE/MMIO_UART_SIZE and MMIO_CYCLE_CNT_BASE/MMIO_CYCLE_CNT_SIZE.
    logic [63:0] cycle_count;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) cycle_count <= '0;
        else        cycle_count <= cycle_count + 64'd1;
    end

    assign read_data = '0;

endmodule
