`include "dp_defs.vh"

// Stage 5 unsigned group-magnitude by scale-mantissa-pair multiplier (sign travels separately).
// Precision  | A S | A I | A F | B S | B I | B F | Y S | Y I | Y F
// ---------- | --- | --- | --- | --- | --- | --- | --- | --- | ---
// NVFP4      | 0   | 10  | 4   | 0   | 2   | 6   | 0   | 12  | 10
// HiF4 multi | 0   | 8   | 6   | 0   | 2   | 6   | 0   | 10  | 12
// HiF4 E     | 0   | 10  | 4   | 0   | 2   | 6   | 0   | 12  | 10
module dp_scale_multiply #(
  parameter integer MAG_W   = `DP_SCALE_SOP_W - 1,
  parameter integer COEFF_W = 2 * `DP_SCALE_M,
  parameter integer FAST = 0
) (
  input  wire [          MAG_W-1:0] in_magnitude,
  input  wire [        COEFF_W-1:0] in_coefficient,
  output wire [MAG_W+COEFF_W-1:0]   out_product
);

  dp_mul_unsigned #(.A_W(MAG_W), .B_W(COEFF_W), .FAST(FAST)) u_scale_product (
    .in_a        (in_magnitude),
    .in_b        (in_coefficient),
    .out_product (out_product)
  );

endmodule
