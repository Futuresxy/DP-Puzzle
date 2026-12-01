`include "dp_defs.vh"

// Stage 1 dedicated Q4 dual-operand unpacker (MXFP8 E4M3/E5M2, MXFP6 E3M2/E2M3).
// Reuses dp_decode_q_byte, performs pre-S1 4-slot A/B pairing, and captures S1 FFs in 3 bundled DFFEs (85 FFs).
module dp_lane_unpack_q (
  input  wire                                  clock,
  input  wire                                  rst_n,

  // S0 gated Q request and packed A/B operands
  input  wire                                  in_valid,
  input  wire [`DP_TYPE_W-1:0]                 in_datatype,
  input  wire [`DP_LANE_W-1:0]                 in_a,
  input  wire [`DP_LANE_W-1:0]                 in_b,

  // S1 registered compact Q4 magnitudes (4x U4 I1F3), unified exponents (4x U5 bias=15), and paired sideband
  output wire [`DP_Q_LANES*`DP_MUL_LO-1:0]     out_a_magnitudes,
  output wire [`DP_Q_LANES*`DP_MUL_LO-1:0]     out_b_magnitudes,
  output wire [`DP_Q_LANES*`DP_Q_EXP_W-1:0]    out_a_exponents,
  output wire [`DP_Q_LANES*`DP_Q_EXP_W-1:0]    out_b_exponents,
  output wire [`DP_Q_LANES-1:0]                out_product_negative,
  output wire [`DP_Q_LANES-1:0]                out_product_active,
  output wire [`DP_SPECIAL_W-1:0]              out_special,
  output wire                                  out_all_negative
);

  // 1. Combinational 4-slot Q decode and pre-S1 A/B pairing
  wire [`DP_Q_LANES*`DP_MUL_LO-1:0]  a_magnitudes_d;
  wire [`DP_Q_LANES*`DP_MUL_LO-1:0]  b_magnitudes_d;
  wire [`DP_Q_LANES*`DP_Q_EXP_W-1:0] a_exponents_d;
  wire [`DP_Q_LANES*`DP_Q_EXP_W-1:0] b_exponents_d;
  wire [`DP_Q_LANES-1:0]             product_negative_d;
  wire [`DP_Q_LANES-1:0]             product_active_d;
  wire [`DP_Q_LANES-1:0]             nan_sources;
  wire [`DP_Q_LANES-1:0]             invalid_sources;
  wire [`DP_Q_LANES-1:0]             positive_inf_sources;
  wire [`DP_Q_LANES-1:0]             negative_inf_sources;
  wire [`DP_SPECIAL_W-1:0]           special_d;
  wire                               all_negative_d;

  genvar element_index;
  generate
    for (element_index = 0; element_index < `DP_Q_LANES; element_index = element_index + 1) begin : g_slot
      localparam integer Q_LSB = element_index * `DP_QUARTER_W;

      wire                       a_sign;
      wire                       b_sign;
      wire [`DP_NUM_CLASS_W-1:0] a_class;
      wire [`DP_NUM_CLASS_W-1:0] b_class;
      wire                       a_signaling;
      wire                       b_signaling;
      wire                       pair_nan;
      wire                       pair_inf;
      wire                       pair_zero;
      wire                       pair_infinity;

      dp_decode_q_byte u_q_a (
        .in_byte       (in_a[Q_LSB+:`DP_QUARTER_W]),
        .in_datatype   (in_datatype),
        .out_magnitude (a_magnitudes_d[element_index*`DP_MUL_LO+:`DP_MUL_LO]),
        .out_exponent  (a_exponents_d[element_index*`DP_Q_EXP_W+:`DP_Q_EXP_W]),
        .out_sign      (a_sign),
        .out_class     (a_class),
        .out_signaling (a_signaling)
      );

      dp_decode_q_byte u_q_b (
        .in_byte       (in_b[Q_LSB+:`DP_QUARTER_W]),
        .in_datatype   (in_datatype),
        .out_magnitude (b_magnitudes_d[element_index*`DP_MUL_LO+:`DP_MUL_LO]),
        .out_exponent  (b_exponents_d[element_index*`DP_Q_EXP_W+:`DP_Q_EXP_W]),
        .out_sign      (b_sign),
        .out_class     (b_class),
        .out_signaling (b_signaling)
      );

      assign pair_nan                            = (a_class == `DP_CLASS_NAN)  | (b_class == `DP_CLASS_NAN);
      assign pair_inf                            = (a_class == `DP_CLASS_INF)  | (b_class == `DP_CLASS_INF);
      assign pair_zero                           = (a_class == `DP_CLASS_ZERO) | (b_class == `DP_CLASS_ZERO);
      assign pair_infinity                       = pair_inf & ~pair_zero & ~pair_nan;
      assign product_negative_d[element_index]   = a_sign ^ b_sign;
      assign product_active_d[element_index]     = (a_class == `DP_CLASS_FINITE) & (b_class == `DP_CLASS_FINITE);
      assign nan_sources[element_index]          = pair_nan;
      assign invalid_sources[element_index]      = a_signaling | b_signaling | (pair_inf & pair_zero);
      assign positive_inf_sources[element_index] = pair_infinity & ~product_negative_d[element_index];
      assign negative_inf_sources[element_index] = pair_infinity & product_negative_d[element_index];
    end
  endgenerate

  assign special_d[`DP_SP_NAN]     = |nan_sources;
  assign special_d[`DP_SP_POS_INF] = |positive_inf_sources;
  assign special_d[`DP_SP_NEG_INF] = |negative_inf_sources;
  assign special_d[`DP_SP_INVALID] = (|invalid_sources) | ((|positive_inf_sources) & (|negative_inf_sources));
  assign all_negative_d            = &product_negative_d;

  // 2. Unified Stage 1 register boundary (3 bundled same-enable DFFE banks)
  wire s0_en;
  assign s0_en = rst_n & in_valid;

  dp_lib_DFFE #(.WIDTH(2 * `DP_Q_LANES * `DP_MUL_LO))
  ff_s0_s1_magnitudes (.clock(clock), .in_en(s0_en), .in_d({a_magnitudes_d, b_magnitudes_d}), .out_q({out_a_magnitudes, out_b_magnitudes}));
  dp_lib_DFFE #(.WIDTH(2 * `DP_Q_LANES * `DP_Q_EXP_W))
  ff_s0_s1_exponents (.clock(clock), .in_en(s0_en), .in_d({a_exponents_d, b_exponents_d}), .out_q({out_a_exponents, out_b_exponents}));
  dp_lib_DFFE #(.WIDTH(2 * `DP_Q_LANES + `DP_SPECIAL_W + 1))
  ff_s0_s1_sideband (.clock(clock), .in_en(s0_en), .in_d({product_negative_d, product_active_d, special_d, all_negative_d}), .out_q({out_product_negative, out_product_active, out_special, out_all_negative}));

endmodule
