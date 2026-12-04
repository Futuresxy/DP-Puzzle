`include "dp_defs.vh"

// Fixed-width unsigned logical right barrel shifter implementing round-toward-zero (RTZ).
// Supports narrow MSB-aligned inputs (IN_W <= W) with compile-time constant zero padding on LSBs,
// enabling static pruning of zero-input barrel stages. Shift counts >= W flush to zero.
module dp_rtz_shift #(
  parameter integer W       = 27,
  parameter integer SHIFT_W = 9,
  parameter integer IN_W    = W
) (
  input  wire [   IN_W-1:0] in_magnitude,
  input  wire [SHIFT_W-1:0] in_shift,
  output wire [      W-1:0] out_magnitude
);

  // Compare full shift amount against W before truncating to barrel-control width
  localparam integer WINDOW_COUNT_W = ($clog2(W) < 1) ? 1 : $clog2(W);
  localparam integer COUNT_W        = (WINDOW_COUNT_W < SHIFT_W) ? WINDOW_COUNT_W : SHIFT_W;
  localparam integer COMPARE_W      = ($clog2(W + 1) > SHIFT_W) ? $clog2(W + 1) : SHIFT_W;

  wire [      W-1:0] aligned_in;
  wire [COMPARE_W-1:0] full_amount;

  generate
    if (IN_W == W) begin : g_full_in
      assign aligned_in = in_magnitude;
    end else begin : g_narrow_in
      assign aligned_in = {in_magnitude, {(W - IN_W){1'b0}}};
    end
  endgenerate

  assign full_amount   = {{(COMPARE_W - SHIFT_W){1'b0}}, in_shift};
  assign out_magnitude = (full_amount >= W[COMPARE_W-1:0]) ?
                         {W{1'b0}} :
                         (aligned_in >> in_shift[COUNT_W-1:0]);

endmodule
