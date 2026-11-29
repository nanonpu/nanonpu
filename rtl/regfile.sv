// Register file — see docs/interface_spec.md §2 for the interface spec.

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

    // Defined power-up state: all registers 0, as the FPGA flops start. Without
    // it, a register read before its first write is X in simulation (e.g. C
    // code saving and restoring a callee-saved register on the stack) while
    // hardware sees 0, and the X spreads (PRD NFR-01).
    initial begin
        for (int i = 0; i < 32; i++) regs[i] = '0;
    end

    // Async/combinational reads straight from the stored array. x0 is
    // wired to zero here rather than in the array, so a write to x0 (below)
    // never has to be special-cased on the read side.
    assign rs1_data = (rs1_addr == 5'd0) ? 32'd0 : regs[rs1_addr];
    assign rs2_data = (rs2_addr == 5'd0) ? 32'd0 : regs[rs2_addr];

    // Synchronous write, x0 excluded. No same-cycle write-then-read
    // forwarding: a write committing this edge isn't visible to rs1_data/
    // rs2_data until the next cycle, since those are combinational reads of
    // `regs` as it stood before this edge (interface_spec.md §2).
    always_ff @(posedge clk) begin
        if (rd_we && rd_addr != 5'd0) begin
            regs[rd_addr] <= rd_data;
        end
    end

endmodule
