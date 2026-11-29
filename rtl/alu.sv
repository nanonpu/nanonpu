import nanonpu_pkg::*;

module alu #(parameter int WIDTH = 32) ( // # is for prioity before the parentheses 
    // Everything inside these parentheses is the module's port list — the
    // wires the outside world connects to. "input"/"output" set direction;
    // "logic" is SystemVerilog's general-purpose wire/variable type;
    // "[WIDTH-1:0]" makes it a WIDTH-bit-wide bus (bits WIDTH-1 down to 0).

    input  logic [WIDTH-1:0] a,       // first operand (e.g. value from a register)
    input  logic [WIDTH-1:0] b,       // second operand (e.g. another register, or an immediate)
    input  alu_op_e          alu_op,  // which operation to perform, one of the ALU_* enum values
    output logic [WIDTH-1:0] result,  // the computed result, driven back out to the rest of the CPU
    output logic             zero     // convenience flag: 1 when result == 0 (used for branch comparisons)
);

    // A "localparam" is a constant computed once, local to this module,
    // that nothing outside can override (unlike "parameter" above).
    // $clog2(x) is "ceiling of log base 2 of x" — the number of bits
    // needed to count from 0 up to x-1. For WIDTH=32, $clog2(32) = 5,
    // because 5 bits (0-31) are exactly enough to index every bit position
    // in a 32-bit word. This is the width of a valid shift amount.
    localparam int SHAMT_W = $clog2(WIDTH);

    // "always_comb" declares a block of pure combinational logic: the
    // outputs are recomputed immediately, from scratch, every time ANY
    // input on the right-hand side changes — there is no clock and no
    // memory here, unlike always_ff blocks used for registers/flip-flops.
    always_comb begin
        // "case" picks one branch based on the value of alu_op, like a
        // switch statement in C. "unique" is a SystemVerilog assertion
        // that tells the tool "exactly one branch should ever match" —
        // it will warn/error if two branches overlap or if alu_op somehow
        // takes a value no branch handles (useful for catching bugs).
        unique case (alu_op)
            // Each line below: "when alu_op equals this enum value, drive
            // result with this expression." All ten lines execute the
            // RV32I base integer ALU operations.

            ALU_ADD:  result = a + b;              // addition, wraps silently on overflow (that's how two's-complement add is supposed to behave)
            ALU_SUB:  result = a - b;               // subtraction, same wraparound behavior
            ALU_AND:  result = a & b;               // bitwise AND, bit by bit
            ALU_OR:   result = a | b;               // bitwise OR, bit by bit
            ALU_XOR:  result = a ^ b;               // bitwise XOR, bit by bit

            // SLT = "set less than", signed comparison (used for e.g. SLT, BLT).
            // $signed(x) reinterprets the bit pattern of x as a signed
            // (two's-complement) number instead of SystemVerilog's default
            // unsigned interpretation, so -1 compares as less than 1.
            // "$signed(a) < $signed(b)" evaluates to a single bit (0 or 1).
            // The "{ {(WIDTH-1){1'b0}}, ... }" part is concatenation: it
            // builds a WIDTH-bit value by placing (WIDTH-1) zero bits in
            // front of that single comparison bit, so result is 0 or 1
            // with all the upper bits cleared — RISC-V requires the whole
            // register to be exactly 0 or 1, not just the low bit.
            ALU_SLT:  result = {{(WIDTH-1){1'b0}}, $signed(a) < $signed(b)};

            // SLTU = "set less than unsigned" — same idea, but a and b are
            // compared as plain unsigned numbers (no $signed cast needed,
            // since that's SystemVerilog's default for logic vectors).
            ALU_SLTU: result = {{(WIDTH-1){1'b0}}, a < b};

            // Shifts: RISC-V only uses the low 5 bits of b (b[4:0]) as the
            // shift amount for 32-bit operands, ignoring any higher bits.
            // "b[SHAMT_W-1:0]" slices out exactly those low SHAMT_W (=5)
            // bits of b.
            ALU_SLL:  result = a << b[SHAMT_W-1:0];              // shift left logical: zeros shifted in from the right
            ALU_SRL:  result = a >> b[SHAMT_W-1:0];               // shift right logical: zeros shifted in from the left, unsigned
            ALU_SRA:  result = $signed(a) >>> b[SHAMT_W-1:0];     // shift right arithmetic: the sign bit is copied in from the left instead of zero, so negative numbers stay negative

            // "default" catches any alu_op value not listed above (should
            // never happen if the encoding is used correctly, but every
            // combinational case statement needs a default so result is
            // always defined — otherwise tools can infer an unwanted latch).
            default:  result = '0;
        endcase
    end

    // "assign" drives a wire continuously from an expression (as opposed
    // to inside a procedural always block). Here, zero is simply 1
    // whenever every bit of result is 0, and 0 otherwise. "'0" means
    // "all zero bits, automatically sized to whatever it's compared/assigned to."
    assign zero = (result == '0);

endmodule
