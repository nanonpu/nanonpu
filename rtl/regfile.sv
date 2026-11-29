// Register file — see docs/interface_spec.md §2 for the interface spec.
// TODO(week 1): implement 32x32 regfile, x0 hardwired to zero.

module regfile (
    input  logic        clk,
    input  logic [4:0]  rs1_addr,
    input  logic [4:0]  rs2_addr,
    output logic [31:0] rs1_data,
    output logic [31:0] rs2_data,
    input  logic [4:0]  rd_addr,
    input  logic [31:0] rd_data,
    input  logic        rd_we
);

    logic [31:0] regs [32];

    // TODO: decide write-then-read-same-cycle behavior (see spec) before filling this in.
    assign rs1_data = '0;
    assign rs2_data = '0;

endmodule
