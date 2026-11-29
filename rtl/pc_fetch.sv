// Program counter / instruction fetch — see docs/interface_spec.md §5.
// RESET_PC defaults to nanonpu_pkg::RESET_PC, the shared reset address.
// TODO(week 1): implement next-PC select (jump > branch > pc+4) and reset address.

module pc_fetch #(
    parameter logic [31:0] RESET_PC = nanonpu_pkg::RESET_PC
) (
    input  logic        clk,
    input  logic        rst_n,
    input  logic        branch_taken,
    input  logic [31:0] branch_target,
    input  logic        jump_taken,
    input  logic [31:0] jump_target,
    output logic [31:0] pc,
    output logic [31:0] pc_plus4
);

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            pc <= RESET_PC;
        end else if (jump_taken) begin
            pc <= jump_target;
        end else if (branch_taken) begin
            pc <= branch_target;
        end else begin
            pc <= pc + 32'd4;
        end
    end

    assign pc_plus4 = pc + 32'd4;

endmodule
