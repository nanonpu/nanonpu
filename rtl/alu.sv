import nanonpu_pkg::*;

module alu #(parameter int WIDTH = 32) (
    input  logic [WIDTH-1:0] a,
    input  logic [WIDTH-1:0] b,
    input  alu_op_e          alu_op,
    output logic [WIDTH-1:0] result,
    output logic             zero
);

    localparam int SHAMT_W = $clog2(WIDTH);

    always_comb begin
        unique case (alu_op)
            ALU_ADD:  result = a + b;
            ALU_SUB:  result = a - b;
            ALU_AND:  result = a & b;
            ALU_OR:   result = a | b;
            ALU_XOR:  result = a ^ b;
            ALU_SLT:  result = {{(WIDTH-1){1'b0}}, $signed(a) < $signed(b)};
            ALU_SLTU: result = {{(WIDTH-1){1'b0}}, a < b};
            ALU_SLL:  result = a << b[SHAMT_W-1:0];
            ALU_SRL:  result = a >> b[SHAMT_W-1:0];
            ALU_SRA:  result = $signed(a) >>> b[SHAMT_W-1:0];
            default:  result = '0;
        endcase
    end

    assign zero = (result == '0);

endmodule
