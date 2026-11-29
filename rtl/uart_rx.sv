// UART receiver — 8N1. See docs/interface_spec.md §8.
// TODO(week 1): implement baud-rate divider, start-bit detect, and shift-in state machine.

module uart_rx #(
    parameter int CLK_FREQ_HZ = 100_000_000,
    parameter int BAUD_RATE   = 115_200
) (
    input  logic       clk,
    input  logic        rst_n,
    input  logic        rx,
    output logic [7:0]  data,
    output logic        data_ready,
    input  logic        data_read_ack
);

    // TODO: baud tick generation + shift register state machine.
    assign data       = '0;
    assign data_ready = 1'b0;

endmodule
