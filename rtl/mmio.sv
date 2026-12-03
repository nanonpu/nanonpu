// Memory-mapped I/O: UART, cycle counter, 7-segment DISPLAY register, and
// optional NPU register bridge.
// See docs/interface_spec.md
// §8 for the address map and register layout; the bases and sizes come from
// nanonpu_pkg.sv. `hit` tells the core this access belongs to MMIO, not main
// memory: take read_data from here and don't write data_mem.
//
// Registers are word-aligned and addr[1:0] is ignored. read_data depends only
// on addr; side effects (send a byte, clear rx_ready) happen on the clock
// edge that ends a mem_write / mem_read cycle.

import nanonpu_pkg::*;

module mmio #(
    parameter int CLK_FREQ_HZ = 100_000_000,
    parameter int BAUD_RATE   = 115_200,
    parameter bit ENABLE_NPU  = 1'b0
) (
    input  logic        clk,
    input  logic        rst_n,
    input  logic [31:0] addr,
    input  logic [31:0] write_data,
    input  logic        mem_read,
    input  logic        mem_write,
    output logic [31:0] read_data,
    output logic        hit,
    output logic        uart_tx,
    input  logic        uart_rx,
    output logic [19:0] display,      // DISPLAY register, to fpga_top's 7-segment driver
    output logic [4:0]  npu_reg_offset,
    output logic        npu_reg_write,
    input  logic [31:0] npu_reg_rdata
);

    // Word index inside each region.
    localparam logic [1:0] UART_TXDATA = 2'd0; // +0x0  W: send write_data[7:0]
    localparam logic [1:0] UART_STATUS = 2'd1; // +0x4  R: {rx_ready, tx_busy}
    localparam logic [1:0] UART_RXDATA = 2'd2; // +0x8  R: received byte, clears rx_ready
    localparam logic       CYCLE_LO    = 1'b0; // +0x0  R: cycle_count[31:0]
    localparam logic       CYCLE_HI    = 1'b1; // +0x4  R: cycle_count[63:32]

    logic [31:0] uart_off, cycle_off, npu_off, disp_off;
    logic        uart_sel, cycle_sel, npu_sel, disp_sel;

    assign uart_off  = addr - MMIO_UART_BASE;
    assign cycle_off = addr - MMIO_CYCLE_CNT_BASE;
    assign npu_off   = addr - MMIO_NPU_BASE;
    assign disp_off  = addr - MMIO_DISPLAY_BASE;
    assign uart_sel  = (uart_off  < MMIO_UART_SIZE);
    assign cycle_sel = (cycle_off < MMIO_CYCLE_CNT_SIZE);
    assign npu_sel   = ENABLE_NPU && (npu_off < MMIO_NPU_SIZE);
    assign disp_sel  = (disp_off < MMIO_DISPLAY_SIZE);
    assign hit       = uart_sel || cycle_sel || npu_sel || disp_sel;
    assign npu_reg_offset = npu_off[4:0];
    assign npu_reg_write  = npu_sel && mem_write && (addr[1:0] == 2'b00);

    logic [63:0] cycle_count;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) cycle_count <= '0;
        else        cycle_count <= cycle_count + 64'd1;
    end

    // DISPLAY: [15:0] four hex digits, [19:16] per-digit enable (NAN-80).
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n)                     display <= '0;
        else if (mem_write && disp_sel) display <= write_data[19:0];
    end

    logic       tx_start, tx_busy;
    logic       rx_ack, rx_ready;
    logic [7:0] rx_data;

    assign tx_start = mem_write && uart_sel && (uart_off[3:2] == UART_TXDATA);
    assign rx_ack   = mem_read  && uart_sel && (uart_off[3:2] == UART_RXDATA);

    uart_tx #(.CLK_FREQ_HZ(CLK_FREQ_HZ), .BAUD_RATE(BAUD_RATE)) u_tx (
        .clk   (clk),
        .rst_n (rst_n),
        .data  (write_data[7:0]),
        .start (tx_start),
        .busy  (tx_busy),
        .tx    (uart_tx)
    );

    uart_rx #(.CLK_FREQ_HZ(CLK_FREQ_HZ), .BAUD_RATE(BAUD_RATE)) u_rx (
        .clk           (clk),
        .rst_n         (rst_n),
        .rx            (uart_rx),
        .data          (rx_data),
        .data_ready    (rx_ready),
        .data_read_ack (rx_ack)
    );

    always_comb begin
        read_data = '0;
        if (uart_sel) begin
            unique case (uart_off[3:2])
                UART_STATUS: read_data = {30'b0, rx_ready, tx_busy};
                UART_RXDATA: read_data = {24'b0, rx_data};
                default:     read_data = '0;
            endcase
        end else if (disp_sel) begin
            read_data = {12'b0, display};
        end else if (cycle_sel) begin
            read_data = (cycle_off[2] == CYCLE_HI) ? cycle_count[63:32] : cycle_count[31:0];
        end else if (npu_sel && (addr[1:0] == 2'b00)) begin
            read_data = npu_reg_rdata;
        end
    end

endmodule
