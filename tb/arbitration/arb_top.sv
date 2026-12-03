// Test-only wrapper for NAN-69: the real core and the real NPU sharing
// data_mem through mem_arbiter. The NPU's registers are driven by the
// testbench; wiring them into the CPU's MMIO decode is NAN-70.

module arb_top #(
    parameter MEM_INIT_FILE = ""
) (
    input  logic        clk,
    input  logic        rst_n,
    output logic        uart_tx,
    input  logic        uart_rx,
    input  logic [4:0]  npu_reg_offset,
    input  logic        npu_reg_write,
    input  logic [31:0] npu_reg_wdata,
    output logic [31:0] npu_reg_rdata
);

    logic        npu_valid, npu_write, npu_ready;
    logic [31:0] npu_addr, npu_wdata;
    logic [7:0]  npu_rdata;

    core #(.MEM_INIT_FILE(MEM_INIT_FILE), .BAUD_RATE(6_250_000)) u_core (
        .clk           (clk),
        .rst_n         (rst_n),
        .uart_tx       (uart_tx),
        .uart_rx       (uart_rx),
        .npu_mem_valid (npu_valid),
        .npu_mem_write (npu_write),
        .npu_mem_addr  (npu_addr),
        .npu_mem_wdata (npu_wdata),
        .npu_mem_ready (npu_ready),
        .npu_mem_rdata (npu_rdata),
        .npu_reg_offset (),
        .npu_reg_write  (),
        .npu_reg_wdata  (),
        .npu_reg_rdata  (32'b0)
    );

    npu u_npu (
        .clk        (clk),
        .rst_n      (rst_n),
        .reg_offset (npu_reg_offset),
        .reg_write  (npu_reg_write),
        .reg_wdata  (npu_reg_wdata),
        .reg_rdata  (npu_reg_rdata),
        .mem_valid  (npu_valid),
        .mem_write  (npu_write),
        .mem_addr   (npu_addr),
        .mem_wdata  (npu_wdata),
        .mem_ready  (npu_ready),
        .mem_rdata  (npu_rdata)
    );

endmodule
