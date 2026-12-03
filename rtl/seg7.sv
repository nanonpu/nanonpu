// 4-digit 7-segment display driver for the Basys 3 (NAN-80).
// See docs/interface_spec.md §9.
//
// `value` is the DISPLAY register (§8): [15:0] four hex digits, digit i in
// [4i+3:4i] with digit 0 the rightmost, and [19:16] the per-digit enables.
// The board's digits share one set of segment lines and each has its own
// anode, so the driver lights one digit at a time and cycles through all
// four. Every digit is lit for 2^(SCAN_BITS-2) clocks: 1.3 ms at the 25 MHz
// CPU clock, so the whole display refreshes at about 190 Hz, too fast to see.
//
// The display is common-anode: `an`, `seg` and `dp` are all active-low.

module seg7 #(
    parameter int SCAN_BITS = 17
) (
    input  logic        clk,
    input  logic        rst_n,
    input  logic [19:0] value,
    output logic [6:0]  seg,    // {g,f,e,d,c,b,a}, 0 = segment on
    output logic        dp,     // decimal point, always off (1)
    output logic [3:0]  an      // digit anodes, 0 = digit on
);

    logic [SCAN_BITS-1:0] scan;
    logic [1:0]           sel;
    logic [3:0]           nibble;
    logic [6:0]           lit;  // active-high {g,f,e,d,c,b,a}

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) scan <= '0;
        else        scan <= scan + 1'b1;
    end

    assign sel    = scan[SCAN_BITS-1 -: 2];
    assign nibble = value[4*sel +: 4];

    always_comb begin
        unique case (nibble)
            4'h0: lit = 7'h3F;
            4'h1: lit = 7'h06;
            4'h2: lit = 7'h5B;
            4'h3: lit = 7'h4F;
            4'h4: lit = 7'h66;
            4'h5: lit = 7'h6D;
            4'h6: lit = 7'h7D;
            4'h7: lit = 7'h07;
            4'h8: lit = 7'h7F;
            4'h9: lit = 7'h6F;
            4'hA: lit = 7'h77;
            4'hB: lit = 7'h7C;
            4'hC: lit = 7'h39;
            4'hD: lit = 7'h5E;
            4'hE: lit = 7'h79;
            4'hF: lit = 7'h71;
        endcase
    end

    assign seg = ~lit;
    assign dp  = 1'b1;
    assign an  = value[16 + sel] ? ~(4'b0001 << sel) : 4'b1111;

endmodule
