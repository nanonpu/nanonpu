// FPGA top level — see docs/interface_spec.md §9.
// Week 1 scope: standalone blink / UART-echo test, independent of the CPU core.
// TODO(week 3): wire in the CPU core once it passes simulation.

module fpga_top (
    input  logic clk_ext,
    input  logic rst_btn,
    output logic uart_tx_pin,
    input  logic uart_rx_pin,
    output logic led
);

    // TODO: clock management (PLL/MMCM) and reset synchronization.
    logic clk;
    logic rst_n;
    assign clk   = clk_ext;
    assign rst_n = ~rst_btn;

    // TODO(week 1): blink counter to prove clk/reset on hardware.
    logic [23:0] blink_counter;
    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) blink_counter <= '0;
        else        blink_counter <= blink_counter + 24'd1;
    end
    assign led = blink_counter[23];

    // TODO(week 1): UART echo test — loop uart_rx_pin back to uart_tx_pin via uart_rx/uart_tx.
    assign uart_tx_pin = 1'b1;

endmodule
