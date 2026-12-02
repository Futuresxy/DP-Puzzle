`include "dp_defs.vh"

// Stage 2 combinational lane exponent adder bank (T/H/Q only; 30b compact output).
// HiF4 e2 addition bypasses this bank via a 2-gate half-adder in dp_lane, leaving all 4 adders
// isolated to zero during E and INT8 cycles and trimming wide-adder inputs to a 2-to-1 mux.
module dp_exponent_bank (
  input  wire                          in_high_precision0,
  input  wire                          in_high_precision1,
  input  wire                          in_is_q,
  input  wire [`DP_UNPACK_EXP_W-1:0]   in_a_exponents,
  input  wire [`DP_UNPACK_EXP_W-1:0]   in_b_exponents,

  // Compact zero-waste logical exponent sums (2x9b + 2x6b = 30b)
  output wire [`DP_PRODUCT_EXP_W-1:0]  out_e0,
  output wire [`DP_PRODUCT_EXP_W-1:0]  out_e1,
  output wire [`DP_Q_EXP_W:0]          out_e2,
  output wire [`DP_Q_EXP_W:0]          out_e3
);

  // 2. Two wide (8b -> 9b) and two narrow (5b -> 6b) unsigned exponent adders
  wire [`DP_PRODUCT_EXP_W-1:0] wide_sum   [0:`DP_MUL_BANKS-1];
  wire [        `DP_Q_EXP_W:0] narrow_sum [0:`DP_MUL_BANKS-1];

  genvar bank_index;
  generate
    for (bank_index = 0; bank_index < `DP_MUL_BANKS; bank_index = bank_index + 1) begin : g_bank
      localparam integer EXP_BASE = bank_index * `DP_UNPACK_ATOM_EXP_W;

      wire                   en_h;
      wire                   en_q;
      wire [  `DP_EXP_W-1:0] a_wide;
      wire [  `DP_EXP_W-1:0] b_wide;
      wire [`DP_Q_EXP_W-1:0] a_narrow;
      wire [`DP_Q_EXP_W-1:0] b_narrow;

      assign en_h     = (bank_index == 0) ? in_high_precision0 : in_high_precision1;
      assign en_q     = in_is_q;

      // H and Q share the low exponent bits. The high bits exist only for H.
      assign a_wide   = {({(`DP_EXP_W-`DP_Q_EXP_W){en_h}} &
                          in_a_exponents[EXP_BASE+`DP_Q_EXP_W+:(`DP_EXP_W-`DP_Q_EXP_W)]),
                         ({`DP_Q_EXP_W{en_h | en_q}} & in_a_exponents[EXP_BASE+:`DP_Q_EXP_W])};
      assign b_wide   = {({(`DP_EXP_W-`DP_Q_EXP_W){en_h}} &
                          in_b_exponents[EXP_BASE+`DP_Q_EXP_W+:(`DP_EXP_W-`DP_Q_EXP_W)]),
                         ({`DP_Q_EXP_W{en_h | en_q}} & in_b_exponents[EXP_BASE+:`DP_Q_EXP_W])};
      assign a_narrow = {`DP_Q_EXP_W{en_q}} & in_a_exponents[EXP_BASE+`DP_Q_EXP_W+:`DP_Q_EXP_W];
      assign b_narrow = {`DP_Q_EXP_W{en_q}} & in_b_exponents[EXP_BASE+`DP_Q_EXP_W+:`DP_Q_EXP_W];

      dp_exponent_add #(.W(`DP_EXP_W))   u_wide_add   (.in_a(a_wide),   .in_b(b_wide),   .out_sum(wide_sum[bank_index]));
      dp_exponent_add #(.W(`DP_Q_EXP_W)) u_narrow_add (.in_a(a_narrow), .in_b(b_narrow), .out_sum(narrow_sum[bank_index]));
    end
  endgenerate

  // 3. Compact routing (only e1 needs a 2-to-1 mux between H bank 1 and Q bank 0 odd)
  assign out_e0 = wide_sum[0];
  assign out_e1 = in_is_q ? {{(`DP_PRODUCT_EXP_W - `DP_Q_EXP_W - 1){1'b0}}, narrow_sum[0]} : wide_sum[1];
  assign out_e2 = wide_sum[1][`DP_Q_EXP_W:0];
  assign out_e3 = narrow_sum[1];

endmodule
