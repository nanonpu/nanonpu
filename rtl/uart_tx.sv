// UART transmitter — 8N1. See docs/interface_spec.md §8.
// TODO(week 1): implement baud-rate divider and shift-out state machine.

module uart_tx #(
    parameter int CLK_FREQ_HZ = 100_000_000,
    parameter int BAUD_RATE   = 115_200
) (
    input  logic       clk,
    input  logic        rst_n,
    input  logic [7:0]  data,
    input  logic        start,
    output logic        busy,
    output logic        tx
);

    // TODO: baud tick generation + shift register state machine.
    assign tx   = 1'b1; // idle high
    assign busy = 1'b0;

endmodule
