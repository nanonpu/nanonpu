// Program counter / instruction fetch — see docs/interface_spec.md §5.
// RESET_PC defaults to nanonpu_pkg::RESET_PC, the shared reset address.
//
// pc_next is the combinational next-PC mux (jump > branch > pc + 4), held at
// RESET_PC while rst_n is low. It is the value pc takes on the next rising
// edge, and it drives data_mem's fetch port, which registers the
// instruction on that same edge (block RAM, NAN-85).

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
    output logic [31:0] pc_plus4,
    output logic [31:0] pc_next
);

    assign pc_plus4 = pc + 32'd4;

    always_comb begin
        if (!rst_n)            pc_next = RESET_PC;
        else if (jump_taken)   pc_next = jump_target;
        else if (branch_taken) pc_next = branch_target;
        else                   pc_next = pc_plus4;
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) pc <= RESET_PC;
        else        pc <= pc_next;
    end

endmodule
