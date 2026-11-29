// UART receiver, 8N1, LSB first. See docs/interface_spec.md §8.
// `rx` is an asynchronous pin, so it goes through a 2-flop synchronizer.
// A falling edge starts a frame; the start bit is re-checked half a bit
// later (shorter low glitches are ignored), then each data bit and the stop
// bit are sampled mid-bit. A frame whose stop bit is 0 is discarded.
// `data_ready` is set when a byte lands and cleared by `data_read_ack`; a new
// byte overwrites an unread one (no overrun flag). Same bit period as uart_tx.

module uart_rx #(
    parameter int CLK_FREQ_HZ = 100_000_000,
    parameter int BAUD_RATE   = 115_200
) (
    input  logic       clk,
    input  logic       rst_n,
    input  logic       rx,
    output logic [7:0] data,
    output logic       data_ready,
    input  logic       data_read_ack
);

    localparam int DIV          = (CLK_FREQ_HZ + 8 * BAUD_RATE) / (16 * BAUD_RATE);
    localparam int CLKS_PER_BIT = 16 * DIV;
    localparam int CNT_W        = $clog2(CLKS_PER_BIT);

    typedef enum logic [1:0] {IDLE, START, DATA, STOP} state_e;

    state_e           state;
    logic             rx_meta, rx_sync;
    logic [CNT_W-1:0] clk_cnt;
    logic [2:0]       bit_idx;
    logic [7:0]       shift;
    logic             byte_done;

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            rx_meta <= 1'b1;
            rx_sync <= 1'b1;
        end else begin
            rx_meta <= rx;
            rx_sync <= rx_meta;
        end
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state     <= IDLE;
            clk_cnt   <= '0;
            bit_idx   <= '0;
            shift     <= '0;
            data      <= '0;
            byte_done <= 1'b0;
        end else begin
            byte_done <= 1'b0;
            unique case (state)
                IDLE: begin
                    clk_cnt <= '0;
                    if (!rx_sync) state <= START;
                end
                START: begin
                    if (clk_cnt == CNT_W'(CLKS_PER_BIT / 2 - 1)) begin
                        clk_cnt <= '0;
                        bit_idx <= '0;
                        state   <= rx_sync ? IDLE : DATA;
                    end else begin
                        clk_cnt <= clk_cnt + 1'b1;
                    end
                end
                DATA: begin
                    if (clk_cnt == CNT_W'(CLKS_PER_BIT - 1)) begin
                        clk_cnt <= '0;
                        shift   <= {rx_sync, shift[7:1]};
                        bit_idx <= bit_idx + 3'd1;
                        if (bit_idx == 3'd7) state <= STOP;
                    end else begin
                        clk_cnt <= clk_cnt + 1'b1;
                    end
                end
                STOP: begin
                    if (clk_cnt == CNT_W'(CLKS_PER_BIT - 1)) begin
                        clk_cnt <= '0;
                        state   <= IDLE;
                        if (rx_sync) begin
                            data      <= shift;
                            byte_done <= 1'b1;
                        end
                    end else begin
                        clk_cnt <= clk_cnt + 1'b1;
                    end
                end
            endcase
        end
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n)              data_ready <= 1'b0;
        else if (byte_done)      data_ready <= 1'b1;
        else if (data_read_ack)  data_ready <= 1'b0;
    end

endmodule
