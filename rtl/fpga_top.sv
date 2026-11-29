// Standalone Basys 3 clock/reset, LED blink, and UART echo.
module fpga_top (
    input  logic        clk_ext,
    input  logic        rst_btn,
    output logic        uart_tx_pin,
    input  logic        uart_rx_pin,
    output logic [15:0] led
);
    // Assert reset immediately, release it on the board clock.
    (* ASYNC_REG = "TRUE" *) logic [1:0] reset_sync;
    logic rst_n;
    always_ff @(posedge clk_ext or posedge rst_btn) begin
        if (rst_btn) reset_sync <= '0;
        else         reset_sync <= {reset_sync[0], 1'b1};
    end
    assign rst_n = reset_sync[1];

    // 100 MHz / 2^26 gives LED0 about 1.49 full blink cycles per second.
    logic [25:0] blink_counter;
    always_ff @(posedge clk_ext or negedge rst_n) begin
        if (!rst_n) blink_counter <= '0;
        else        blink_counter <= blink_counter + 1'b1;
    end
    assign led = {15'b0, blink_counter[25]};

    logic [7:0] rx_data;
    logic rx_ready, tx_busy, echo_start;

    // Acknowledge the received byte on the same edge that TX accepts it.
    assign echo_start = rx_ready && !tx_busy;

    uart_rx rx (
        .clk(clk_ext), .rst_n(rst_n), .rx(uart_rx_pin),
        .data(rx_data), .data_ready(rx_ready), .data_read_ack(echo_start)
    );

    uart_tx tx (
        .clk(clk_ext), .rst_n(rst_n), .data(rx_data),
        .start(echo_start), .busy(tx_busy), .tx(uart_tx_pin)
    );
endmodule
