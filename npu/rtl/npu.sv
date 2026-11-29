// Standalone NAN-67 NPU. The MMIO bridge and memory arbiter connect in NAN-70.
module npu (
    input  logic        clk,
    input  logic        rst_n,
    input  logic [4:0]  reg_offset,
    input  logic        reg_write,
    input  logic [31:0] reg_wdata,
    output logic [31:0] reg_rdata,
    output logic        mem_valid,
    output logic        mem_write,
    output logic [31:0] mem_addr,
    output logic [31:0] mem_wdata,
    input  logic        mem_ready,
    input  logic [7:0]  mem_rdata
);
    typedef enum logic [2:0] {IDLE, CLEAR, LOAD_A, LOAD_B, MAC, STORE} state_t;
    state_t state;
    logic done, error;
    logic [31:0] src_a, src_b, dst, dim_m, dim_k, dim_n;
    logic [15:0] m, k, n;
    logic [16:0] tile_row, tile_col;
    logic [16:0] row, col;
    logic [15:0] inner;
    logic [2:0] lane_row, lane_col;
    logic last_row, last_col;
    logic signed [7:0] a_lane [0:7], b_lane [0:7];
    logic signed [31:0] acc [0:7][0:7];
    logic [34:0] a_end, b_end, c_end;
    logic config_valid;

    // No valid matrix can consume all 64 KiB: C is disjoint from A and B.
    // Check the high bits before using 16-bit dimensions in the datapath.
    assign m = dim_m[15:0];
    assign k = dim_k[15:0];
    assign n = dim_n[15:0];
    assign a_end = {3'b0, src_a} + (35'(m) * 35'(k));
    assign b_end = {3'b0, src_b} + (35'(k) * 35'(n));
    assign c_end = {3'b0, dst} + ((35'(m) * 35'(n)) << 2);
    assign config_valid = dim_m[31:16] == 0 && dim_k[31:16] == 0 && dim_n[31:16] == 0
                       && m != 0 && k != 0 && n != 0 && dst[1:0] == 0
                       && a_end <= 35'd65536 && b_end <= 35'd65536 && c_end <= 35'd65536
                       && (c_end <= {3'b0, src_a} || a_end <= {3'b0, dst})
                       && (c_end <= {3'b0, src_b} || b_end <= {3'b0, dst});

    always_comb begin
        case (reg_offset)
            5'h04: reg_rdata = {29'b0, error, (state != IDLE), done};
            5'h08: reg_rdata = src_a;
            5'h0c: reg_rdata = src_b;
            5'h10: reg_rdata = dst;
            5'h14: reg_rdata = dim_m;
            5'h18: reg_rdata = dim_k;
            5'h1c: reg_rdata = dim_n;
            default: reg_rdata = '0;
        endcase
    end

    assign row = tile_row + 17'(lane_row);
    assign col = tile_col + 17'(lane_col);
    assign last_row = lane_row == 3'd7 || row + 17'd1 == {1'b0, m};
    assign last_col = lane_col == 3'd7 || col + 17'd1 == {1'b0, n};

    // Reads request one byte, writes commit a complete little-endian word.
    // A request is accepted on a rising edge with both valid and ready high.
    always_comb begin
        mem_valid = 1'b1;
        mem_write = 1'b0;
        mem_addr = '0;
        mem_wdata = '0;
        case (state)
            LOAD_A: mem_addr = src_a + 32'(row) * 32'(k) + 32'(inner);
            LOAD_B: mem_addr = src_b + 32'(inner) * 32'(n) + 32'(col);
            STORE: begin
                mem_write = 1'b1;
                mem_addr = dst + ((32'(row) * 32'(n) + 32'(col)) << 2);
                mem_wdata = acc[lane_row][lane_col];
            end
            default: mem_valid = 1'b0;
        endcase
    end

    // Load one column of A and one row of B, then accumulate their
    // outer product in parallel. Unused edge lanes are never stored.
    for (genvar i = 0; i < 8; i++) begin : gen_row
        for (genvar j = 0; j < 8; j++) begin : gen_col
            always_ff @(posedge clk) begin
                if (state == CLEAR)
                    acc[i][j] <= '0;
                else if (state == MAC)
                    acc[i][j] <= acc[i][j] + a_lane[i] * b_lane[j];
            end
        end
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state <= IDLE;
            done <= 1'b0;
            error <= 1'b0;
            src_a <= '0;
            src_b <= '0;
            dst <= '0;
            dim_m <= '0;
            dim_k <= '0;
            dim_n <= '0;
            tile_row <= '0;
            tile_col <= '0;
            inner <= '0;
            lane_row <= '0;
            lane_col <= '0;
        end else begin
            case (state)
                IDLE: if (reg_write) begin
                    case (reg_offset)
                        5'h00: if (reg_wdata[0]) begin
                            done <= 1'b0;
                            error <= !config_valid;
                            if (config_valid) begin
                                tile_row <= '0;
                                tile_col <= '0;
                                state <= CLEAR;
                            end
                        end
                        5'h08: src_a <= reg_wdata;
                        5'h0c: src_b <= reg_wdata;
                        5'h10: dst <= reg_wdata;
                        5'h14: dim_m <= reg_wdata;
                        5'h18: dim_k <= reg_wdata;
                        5'h1c: dim_n <= reg_wdata;
                        default: ;
                    endcase
                end
                CLEAR: begin
                    inner <= '0;
                    lane_row <= '0;
                    lane_col <= '0;
                    state <= LOAD_A;
                end
                LOAD_A: if (mem_ready) begin
                    a_lane[lane_row] <= $signed(mem_rdata);
                    lane_row <= lane_row + 3'd1;
                    if (last_row) begin
                        lane_row <= '0;
                        state <= LOAD_B;
                    end
                end
                LOAD_B: if (mem_ready) begin
                    b_lane[lane_col] <= $signed(mem_rdata);
                    lane_col <= lane_col + 3'd1;
                    if (last_col) begin
                        lane_col <= '0;
                        state <= MAC;
                    end
                end
                MAC: begin
                    if (inner + 16'd1 == k)
                        state <= STORE;
                    else begin
                        inner <= inner + 16'd1;
                        state <= LOAD_A;
                    end
                end
                STORE: if (mem_ready) begin
                    lane_col <= lane_col + 3'd1;
                    if (last_col) begin
                        lane_col <= '0;
                        lane_row <= lane_row + 3'd1;
                        if (last_row) begin
                            if (tile_col + 17'd8 < {1'b0, n}) begin
                                tile_col <= tile_col + 17'd8;
                                state <= CLEAR;
                            end else if (tile_row + 17'd8 < {1'b0, m}) begin
                                tile_col <= '0;
                                tile_row <= tile_row + 17'd8;
                                state <= CLEAR;
                            end else begin
                                done <= 1'b1;
                                state <= IDLE;
                            end
                        end
                    end
                end
                default: state <= IDLE;
            endcase
        end
    end
endmodule
