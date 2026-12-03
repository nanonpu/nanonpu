// Basys 3 top level: the integrated RV32I core and NPU on the board.
// See docs/interface_spec.md §9.
//
//   clk_ext 100 MHz --/4--> clk_cpu 25 MHz --> core (and its UART/MMIO)
//
// The CPU clock is an even divide of the oscillator, so it has a 50% duty
// cycle. That matters because the core uses both edges: block-RAM fetch on
// the rising edge and the data port on the falling edge (§7). Vivado puts it
// on a global clock buffer; fpga/constraints.xdc declares it as a generated
// clock so timing is checked against 25 MHz.
//
// The program is baked into the bitstream's block RAM from MEM_INIT_FILE
// (software/elf2mem.sh .hex), so the board runs it straight out of reset.
//
// LEDs: led[0] blinks from the 100 MHz oscillator (about 1.49 Hz, so the
// board clock is alive), led[1] is on while the core is out of reset, and
// the rest are off.
//
// 7-segment display (NAN-80): seg7 shows the core's MMIO DISPLAY register.

module fpga_top #(
    parameter MEM_INIT_FILE = ""
) (
    input  logic        clk_ext,
    input  logic        rst_btn,
    output logic        uart_tx_pin,
    input  logic        uart_rx_pin,
    output logic [15:0] led,
    output logic [6:0]  seg,     // 7-segment cathodes {g..a}, active-low
    output logic        dp,      // decimal point, active-low
    output logic [3:0]  an       // digit anodes, active-low
);

    localparam int CPU_CLK_HZ = 25_000_000;

    // ---- 25 MHz CPU clock -------------------------------------------------
    logic [1:0] clk_div = '0;
    logic       clk_cpu;

    always_ff @(posedge clk_ext) clk_div <= clk_div + 2'd1;
    assign clk_cpu = clk_div[1];

    // ---- Reset: asserts immediately, releases on the CPU clock -----------
    (* ASYNC_REG = "TRUE" *) logic [1:0] rst_sync;
    logic rst_n;

    always_ff @(posedge clk_cpu or posedge rst_btn) begin
        if (rst_btn) rst_sync <= '0;
        else         rst_sync <= {rst_sync[0], 1'b1};
    end
    assign rst_n = rst_sync[1];

    logic        npu_valid, npu_write, npu_ready;
    logic [31:0] npu_addr, npu_wdata;
    logic [7:0]  npu_rdata;
    logic [4:0]  npu_reg_offset;
    logic        npu_reg_write;
    logic [31:0] npu_reg_wdata, npu_reg_rdata;
    logic [19:0] display;

    core #(
        .MEM_INIT_FILE (MEM_INIT_FILE),
        .CLK_FREQ_HZ   (CPU_CLK_HZ),
        .BAUD_RATE     (115_200),
        .ENABLE_NPU    (1'b1)
    ) u_core (
        .clk           (clk_cpu),
        .rst_n         (rst_n),
        .uart_tx       (uart_tx_pin),
        .uart_rx       (uart_rx_pin),
        .display       (display),
        .npu_mem_valid (npu_valid),
        .npu_mem_write (npu_write),
        .npu_mem_addr  (npu_addr),
        .npu_mem_wdata (npu_wdata),
        .npu_mem_ready (npu_ready),
        .npu_mem_rdata (npu_rdata),
        .npu_reg_offset (npu_reg_offset),
        .npu_reg_write  (npu_reg_write),
        .npu_reg_wdata  (npu_reg_wdata),
        .npu_reg_rdata  (npu_reg_rdata)
    );

    npu u_npu (
        .clk        (clk_cpu),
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

    // ---- 7-segment display ------------------------------------------------
    seg7 u_seg7 (
        .clk   (clk_cpu),
        .rst_n (rst_n),
        .value (display),
        .seg   (seg),
        .dp    (dp),
        .an    (an)
    );

    // ---- LEDs ---------------------------------------------------------------
    // 100 MHz / 2^26 gives LED0 about 1.49 full blink cycles per second.
    logic [25:0] blink_counter = '0;
    always_ff @(posedge clk_ext) blink_counter <= blink_counter + 1'b1;

    assign led = {14'b0, rst_n, blink_counter[25]};

endmodule
