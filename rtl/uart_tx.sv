// UART transmitter, 8N1, LSB first. See docs/interface_spec.md §8.
// A `start` pulse while idle latches `data` and sends one frame:
// start bit (0), 8 data bits, stop bit (1). `start` while busy is ignored.
// Bit period = round(CLK_FREQ_HZ / BAUD_RATE) clocks (§8): 868 at 100 MHz,
// 217 at the 25 MHz CPU clock, both within 0.01% of 115200 baud.

module uart_tx #(
    parameter int CLK_FREQ_HZ = 100_000_000,
    parameter int BAUD_RATE   = 115_200
) (
    input  logic       clk,
    input  logic       rst_n,
    input  logic [7:0] data,
    input  logic       start,
    output logic       busy,
    output logic       tx
);

    localparam int CLKS_PER_BIT = (CLK_FREQ_HZ + BAUD_RATE / 2) / BAUD_RATE;
    localparam int CNT_W        = $clog2(CLKS_PER_BIT);

    logic [9:0]       shift;     // {stop, data[7:0], start}, shifted out LSB first
    logic [3:0]       bits_left;
    logic [CNT_W-1:0] clk_cnt;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            shift     <= '1;
            bits_left <= '0;
            clk_cnt   <= '0;
        end else if (bits_left == 4'd0) begin
            if (start) begin
                shift     <= {1'b1, data, 1'b0};
                bits_left <= 4'd10;
                clk_cnt   <= '0;
            end
        end else if (clk_cnt == CNT_W'(CLKS_PER_BIT - 1)) begin
            shift     <= {1'b1, shift[9:1]};
            bits_left <= bits_left - 4'd1;
            clk_cnt   <= '0;
        end else begin
            clk_cnt <= clk_cnt + 1'b1;
        end
    end

    assign busy = (bits_left != 4'd0);
    assign tx   = busy ? shift[0] : 1'b1;

endmodule
