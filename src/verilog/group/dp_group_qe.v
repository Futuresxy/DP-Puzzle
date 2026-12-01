`include "dp_defs.vh"

// QE mixed group (Q8/E16, v2.0 microarchitecture):
// Two synchronized dp_lane_qe units, S2 common Q exponent MAX, 2-bit group mode encoding
// (Q / MXFP4 / SCALED_E), NVFP4/HiF4-gated scale multiply & coefficients, S3 10-bit container
// MSB exponent, and S5 two-lane reduction, 14x8 scale multiply, adder-free dp_lzd, and 3-segment
// precision-gated output magnitude. Output port contract is 1:1 aligned with dp_group.
//
// S5 group output format (SM, P = LOCAL_W - 2, default 25 -> MAG_W = 30):
// Precision / signal | S | I  | F
// ------------------ | - | -- | ---
// MXFP8 / MXFP6      | 1 | 5  | P
// MXFP4              | 1 | 10 | P-5
// NVFP4 / HiF4       | 1 | 12 | P-7
module dp_group_qe #(
  parameter integer LOCAL_W    = `DP_DEFAULT_LOCAL_W,
  parameter integer LANE_SOP_W = LOCAL_W + 1 + $clog2(`DP_Q_LANES),
  parameter integer GROUP_W    = LANE_SOP_W + $clog2(`DP_LANES),
  parameter integer MAG_W      = GROUP_W - 1,
  parameter integer ANCHOR_W   = anchor_width(MAG_W)
) (
  // Control and format configuration
  input  wire                             clock,
  input  wire                             rst_n,
  input  wire                             in_valid,
  input  wire [           `DP_TYPE_W-1:0] in_datatype,

  // Packed 2-lane operands, block scales, and HiF4 shared exponents
  input  wire [`DP_LANES*`DP_LANE_W-1:0]  in_a,
  input  wire [`DP_LANES*`DP_LANE_W-1:0]  in_b,
  input  wire [          `DP_SCALE_W-1:0] in_scale_a,
  input  wire [          `DP_SCALE_W-1:0] in_scale_b,
  input  wire [     `DP_SCALE_TYPE_W-1:0] in_scale_datatype,
  input  wire [                      3:0] in_e1_a,
  input  wire [                      3:0] in_e1_b,
  input  wire [                      1:0] in_e2_a,
  input  wire [                      1:0] in_e2_b,

  // Stage 5 group token outputs (1:1 aligned with dp_group)
  output wire                             out_valid,
  output wire                             out_negative,
  output wire [                MAG_W-1:0] out_magnitude,
  output wire signed [      ANCHOR_W-1:0] out_anchor,
  output wire signed [      ANCHOR_W-1:0] out_compare_exp,
  output wire [        `DP_SPECIAL_W-1:0] out_special
);

  `include "dp_functions.vh"

  localparam integer               COEFF_W            = 2 * `DP_SCALE_M;        // 8 bits
  localparam integer               SCALE_MAG_W        = `DP_SCALE_SOP_W - 1;    // 14 bits
  localparam integer               STRUCTURAL_DROP    = GROUP_W - `DP_SCALE_SOP_W;
  localparam integer               SCALE_PRODUCT_W    = SCALE_MAG_W + COEFF_W;  // 22 bits
  localparam integer               SCALE_LOW_PAD      = MAG_W - SCALE_PRODUCT_W; // 8 bits at LOCAL_W=27
  localparam integer               MAG_HI_W           = SCALE_MAG_W;            // 14 bits
  localparam integer               MAG_MID_W          = COEFF_W;                // 8 bits
  localparam integer               Q_MSB_OFFSET       = MAG_W - 1 - (LOCAL_W - 2) - 2 * `DP_Q_BIAS;
  localparam signed [ANCHOR_W-1:0] MX_MSB_OFFSET      = 9;
  localparam signed [ANCHOR_W-1:0] SCALED_MSB_OFFSET  = 11;

  // Compact 2-bit QE group mode encoding (replaces 4-bit datatype across S1-S5)
  localparam [1:0] MODE_Q        = 2'd0;
  localparam [1:0] MODE_MXFP4    = 2'd1;
  localparam [1:0] MODE_SCALED_E = 2'd2;

  // ==== Lanes & Stage 2 Common Group Exponent MAX (Q only) ====
  wire [          `DP_LANES*LANE_SOP_W-1:0] lane_group_sum;
  wire [`DP_LANES*((`DP_Q_EXP_W+1)+1)-1:0]  lane_exponent_max_candidates;
  wire [                     `DP_LANES-1:0] lane_exponent_max_active;
  wire [                     `DP_LANES-1:0] lane_group_all_negative;
  wire [                     `DP_LANES-1:0] lane_group_valid;
  wire [       `DP_LANES*`DP_SPECIAL_W-1:0] lane_group_special;
  wire signed [            (`DP_Q_EXP_W+1):0] group_prod_exp_max;
  wire                                      max_active;

  genvar lane_index;
  generate
    for (lane_index = 0; lane_index < `DP_LANES; lane_index = lane_index + 1) begin : g_lane
      wire [(`DP_Q_EXP_W+1)-1:0] candidate;
      wire [  `DP_SPECIAL_W-1:0] special_value;

      dp_lane_qe #(
        .LOCAL_W (LOCAL_W)
      ) u_lane (
        .clock                (clock),
        .rst_n                (rst_n),
        .in_valid             (in_valid),
        .in_datatype          (in_datatype),
        .in_a                 (in_a[lane_index*`DP_LANE_W+:`DP_LANE_W]),
        .in_b                 (in_b[lane_index*`DP_LANE_W+:`DP_LANE_W]),
        .in_e1_a              (in_e1_a[lane_index*2+:2]),
        .in_e1_b              (in_e1_b[lane_index*2+:2]),
        .in_e2_a              (in_e2_a[lane_index]),
        .in_e2_b              (in_e2_b[lane_index]),
        .out_candidate        (candidate),
        .out_candidate_active (lane_exponent_max_active[lane_index]),
        .in_group_max         (group_prod_exp_max[(`DP_Q_EXP_W+1)-1:0]),
        .out_valid            (lane_group_valid[lane_index]),
        .out_sop              (lane_group_sum[lane_index*LANE_SOP_W+:LANE_SOP_W]),
        .out_special          (special_value),
        .out_all_negative     (lane_group_all_negative[lane_index])
      );

      assign lane_exponent_max_candidates[lane_index*((`DP_Q_EXP_W+1)+1)+:(`DP_Q_EXP_W+1)+1] = {1'b0, candidate};
      assign lane_group_special[lane_index*`DP_SPECIAL_W+:`DP_SPECIAL_W]                     = special_value;
    end
  endgenerate

  dp_max_tree #(
    .N (`DP_LANES),
    .W ((`DP_Q_EXP_W + 1) + 1)
  ) u_group_exponent_max (
    .in_values  (lane_exponent_max_candidates),
    .in_active  (lane_exponent_max_active),
    .out_max    (group_prod_exp_max),
    .out_active (max_active)
  );

  // ==== Stages 1-4: Block-Scale Unpack, Gated 4x4 Pair Multiply, and 10-bit MSB Exponent ====
  wire [1:0] in_mode;
  wire       in_is_scaled_e;
  wire       r1_valid;
  wire       r2_valid;
  wire       r3_valid;
  wire       r4_valid;
  wire [1:0] r1_mode;
  wire [1:0] r2_mode;
  wire [1:0] r3_mode;
  wire [1:0] r4_mode;
  wire [1:0] r5_mode;
  wire       r1_is_q;
  wire       r1_is_scaled_e;
  wire       r2_is_q;
  wire       r2_is_scaled_e;
  wire       r3_is_scaled_e;
  wire       r4_is_q;
  wire       r4_is_mxfp4;
  wire       r4_is_scaled_e;

  assign in_mode        = (in_datatype < `DP_DT_MXFP4)  ? MODE_Q :
                          (in_datatype == `DP_DT_MXFP4) ? MODE_MXFP4 :
                                                          MODE_SCALED_E;
  assign in_is_scaled_e = (in_mode == MODE_SCALED_E);
  assign r1_is_q        = (r1_mode == MODE_Q);
  assign r1_is_scaled_e = (r1_mode == MODE_SCALED_E);
  assign r2_is_q        = (r2_mode == MODE_Q);
  assign r2_is_scaled_e = (r2_mode == MODE_SCALED_E);
  assign r3_is_scaled_e = (r3_mode == MODE_SCALED_E);
  assign r4_is_q        = (r4_mode == MODE_Q);
  assign r4_is_mxfp4    = (r4_mode == MODE_MXFP4);
  assign r4_is_scaled_e = (r4_mode == MODE_SCALED_E);

  wire [             `DP_SCALE_M-1:0] scale_a_mag_d;
  wire [             `DP_SCALE_M-1:0] scale_b_mag_d;
  wire signed [        `DP_EXP_W-1:0] scale_a_exp_d;
  wire signed [        `DP_EXP_W-1:0] scale_b_exp_d;
  wire                                scale_a_nan_d;
  wire                                scale_b_nan_d;
  wire [             `DP_SCALE_M-1:0] r1_scale_a_mag;
  wire [             `DP_SCALE_M-1:0] r1_scale_b_mag;
  wire signed [        `DP_EXP_W-1:0] r1_scale_a_exp;
  wire signed [        `DP_EXP_W-1:0] r1_scale_b_exp;
  wire                                r1_scale_nan;

  wire [                 COEFF_W-1:0] scale_coeff_d;
  wire [                 COEFF_W-1:0] r2_scale_coeff;
  wire [                 COEFF_W-1:0] r3_scale_coeff;
  wire [                 COEFF_W-1:0] r4_scale_coeff;
  wire signed [`DP_PRODUCT_EXP_W-1:0] scale_exp_sum_d;
  wire signed [`DP_PRODUCT_EXP_W-1:0] r2_scale_exp;
  wire [               `DP_Q_EXP_W:0] r2_prod_exp_max;
  wire                                r2_scale_nan;
  wire                                r3_scale_nan;
  wire                                r4_scale_nan;

  dp_scale_unpack u_scale_unpack_a (
    .in_data       (in_scale_a),
    .in_datatype   (in_scale_datatype),
    .out_magnitude (scale_a_mag_d),
    .out_exponent  (scale_a_exp_d),
    .out_nan       (scale_a_nan_d)
  );

  dp_scale_unpack u_scale_unpack_b (
    .in_data       (in_scale_b),
    .in_datatype   (in_scale_datatype),
    .out_magnitude (scale_b_mag_d),
    .out_exponent  (scale_b_exp_d),
    .out_nan       (scale_b_nan_d)
  );

  // Stage 1 scale registers (scale magnitudes gated strictly to NVFP4/HiF4)
  dp_lib_DFFRU #(.WIDTH(1))
  ff_s0_s1_valid (.clock(clock), .rst_n(rst_n), .in_d(in_valid), .out_q(r1_valid));
  dp_lib_DFFE #(.WIDTH(2 + 2 * `DP_EXP_W + 1))
  ff_s0_s1_scale_exp (.clock(clock), .in_en(rst_n & in_valid), .in_d({in_mode, scale_a_exp_d, scale_b_exp_d, (scale_a_nan_d | scale_b_nan_d)}), .out_q({r1_mode, r1_scale_a_exp, r1_scale_b_exp, r1_scale_nan}));
  dp_lib_DFFE #(.WIDTH(2 * `DP_SCALE_M))
  ff_s0_s1_scale_mag (.clock(clock), .in_en(rst_n & in_valid & in_is_scaled_e), .in_d({scale_a_mag_d, scale_b_mag_d}), .out_q({r1_scale_a_mag, r1_scale_b_mag}));

  // Stage 2 gated 4x4 scale coefficient product and 9-bit signed scale exponent sum
  wire [`DP_SCALE_M-1:0] mul_scale_a;
  wire [`DP_SCALE_M-1:0] mul_scale_b;

  assign mul_scale_a     = (r1_valid & r1_is_scaled_e) ? r1_scale_a_mag : {`DP_SCALE_M{1'b0}};
  assign mul_scale_b     = (r1_valid & r1_is_scaled_e) ? r1_scale_b_mag : {`DP_SCALE_M{1'b0}};
  assign scale_exp_sum_d = $signed({r1_scale_a_exp[`DP_EXP_W-1], r1_scale_a_exp}) +
                           $signed({r1_scale_b_exp[`DP_EXP_W-1], r1_scale_b_exp});

  dp_mul_unsigned #(
    .A_W (`DP_SCALE_M),
    .B_W (`DP_SCALE_M)
  ) u_scale_pair_mul (
    .in_a        (mul_scale_a),
    .in_b        (mul_scale_b),
    .out_product (scale_coeff_d)
  );

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s1_s2_valid (.clock(clock), .rst_n(rst_n), .in_d(r1_valid), .out_q(r2_valid));
  dp_lib_DFFE #(.WIDTH(2 + `DP_PRODUCT_EXP_W + 1))
  ff_s1_s2_scale_exp (.clock(clock), .in_en(rst_n & r1_valid), .in_d({r1_mode, scale_exp_sum_d, r1_scale_nan}), .out_q({r2_mode, r2_scale_exp, r2_scale_nan}));
  dp_lib_DFFE #(.WIDTH(`DP_Q_EXP_W + 1))
  ff_s1_s2_prod_exp_max (.clock(clock), .in_en(rst_n & r1_valid & r1_is_q), .in_d(group_prod_exp_max[`DP_Q_EXP_W:0]), .out_q(r2_prod_exp_max));
  dp_lib_DFFE #(.WIDTH(COEFF_W))
  ff_s1_s2_scale_coeff (.clock(clock), .in_en(rst_n & r1_valid & r1_is_scaled_e), .in_d(scale_coeff_d), .out_q(r2_scale_coeff));

  // Stage 3 10-bit container MSB exponent precomputation
  wire signed [ANCHOR_W-1:0] element_exp_d;
  wire signed [ANCHOR_W-1:0] scale_exp_ext_d;
  wire signed [ANCHOR_W-1:0] coord_offset_d;
  wire signed [ANCHOR_W-1:0] msb_exp_d;
  wire signed [ANCHOR_W-1:0] r3_msb_exp;
  wire signed [ANCHOR_W-1:0] r4_msb_exp;

  assign element_exp_d   = r2_is_q ? $signed({{(ANCHOR_W - `DP_Q_EXP_W - 1){1'b0}}, r2_prod_exp_max}) : {ANCHOR_W{1'b0}};
  assign scale_exp_ext_d = $signed({{(ANCHOR_W - `DP_PRODUCT_EXP_W){r2_scale_exp[`DP_PRODUCT_EXP_W-1]}}, r2_scale_exp});
  assign coord_offset_d  = r2_is_q        ? $signed(Q_MSB_OFFSET[ANCHOR_W-1:0]) :
                           r2_is_scaled_e ? SCALED_MSB_OFFSET :
                                            MX_MSB_OFFSET;
  assign msb_exp_d       = element_exp_d + scale_exp_ext_d + coord_offset_d;

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s2_s3_valid (.clock(clock), .rst_n(rst_n), .in_d(r2_valid), .out_q(r3_valid));
  dp_lib_DFFE #(.WIDTH(2 + ANCHOR_W + 1))
  ff_s2_s3_msb_exp (.clock(clock), .in_en(rst_n & r2_valid), .in_d({r2_mode, msb_exp_d, r2_scale_nan}), .out_q({r3_mode, r3_msb_exp, r3_scale_nan}));
  dp_lib_DFFE #(.WIDTH(COEFF_W))
  ff_s2_s3_scale_coeff (.clock(clock), .in_en(rst_n & r2_valid & r2_is_scaled_e), .in_d(r2_scale_coeff), .out_q(r3_scale_coeff));

  // Stage 4 sideband pipeline registers
  dp_lib_DFFRU #(.WIDTH(1))
  ff_s3_s4_valid (.clock(clock), .rst_n(rst_n), .in_d(r3_valid), .out_q(r4_valid));
  dp_lib_DFFE #(.WIDTH(2 + ANCHOR_W + 1))
  ff_s3_s4_msb_exp (.clock(clock), .in_en(rst_n & r3_valid), .in_d({r3_mode, r3_msb_exp, r3_scale_nan}), .out_q({r4_mode, r4_msb_exp, r4_scale_nan}));
  dp_lib_DFFE #(.WIDTH(COEFF_W))
  ff_s3_s4_scale_coeff (.clock(clock), .in_en(rst_n & r3_valid & r3_is_scaled_e), .in_d(r3_scale_coeff), .out_q(r4_scale_coeff));

  // ==== Stage 5: Two-Lane Sum, Abs, 14x8 Scale Multiply, LZD, and 3-Segment Gated Token ====
  wire signed [      GROUP_W-1:0] group_sum;
  wire                            use_scale_mul;
  wire                            group_negative;
  wire [             GROUP_W-1:0] abs_group_sum;
  wire [         SCALE_MAG_W-1:0] scale_mul_mag;
  wire [             COEFF_W-1:0] scale_mul_coeff;
  wire [     SCALE_PRODUCT_W-1:0] scale_product;
  wire [               MAG_W-1:0] magnitude_d;
  wire                            negative_d;
  wire [    $clog2(MAG_W+1)-1:0]  leading_zeros_d;
  wire                            magnitude_active;

  dp_sum_tree #(
    .N (`DP_LANES),
    .W (LANE_SOP_W)
  ) u_group_sop_add (
    .in_values (lane_group_sum),
    .out_sum   (group_sum)
  );

  assign use_scale_mul   = r4_valid & r4_is_scaled_e;
  assign group_negative  = group_sum[GROUP_W-1];
  assign abs_group_sum   = group_negative ? -group_sum : group_sum;
  assign scale_mul_mag   = use_scale_mul ? abs_group_sum[STRUCTURAL_DROP+:SCALE_MAG_W] : {SCALE_MAG_W{1'b0}};
  assign scale_mul_coeff = use_scale_mul ? r4_scale_coeff : {COEFF_W{1'b0}};

  dp_scale_multiply u_group_scale_mul (
    .in_magnitude   (scale_mul_mag),
    .in_coefficient (scale_mul_coeff),
    .out_product    (scale_product)
  );

  assign magnitude_d = use_scale_mul ? {scale_product, {SCALE_LOW_PAD{1'b0}}} : abs_group_sum[MAG_W-1:0];
  assign negative_d  = group_negative | ((group_sum == 0) & (&lane_group_all_negative));

  dp_lzd #(
    .W (MAG_W)
  ) u_group_leading_detect (
    .in_magnitude (magnitude_d),
    .out_count    (leading_zeros_d),
    .out_active   (magnitude_active)
  );

  // Merge lane specials and propagate scale NaN (consistent with dp_group)
  wire [  `DP_SPECIAL_W-1:0] lane0_special;
  wire [  `DP_SPECIAL_W-1:0] lane1_special;
  wire [  `DP_SPECIAL_W-1:0] merged_special;
  wire                       zero_scale_infinity;
  wire [  `DP_SPECIAL_W-1:0] special_d;
  wire                       group_exp_valid;
  wire signed [ANCHOR_W-1:0] out_msb_exp_d;
  wire signed [ANCHOR_W-1:0] norm_exp_d;

  assign lane0_special             = lane_group_special[0+:`DP_SPECIAL_W];
  assign lane1_special             = lane_group_special[`DP_SPECIAL_W+:`DP_SPECIAL_W];
  assign merged_special            = merge_special(lane0_special, lane1_special);
  assign zero_scale_infinity       = r4_scale_nan & (merged_special[`DP_SP_POS_INF] | merged_special[`DP_SP_NEG_INF]);
  assign special_d[`DP_SP_NAN]     = merged_special[`DP_SP_NAN]     | r4_scale_nan;
  assign special_d[`DP_SP_INVALID] = merged_special[`DP_SP_INVALID] | zero_scale_infinity;
  assign special_d[`DP_SP_POS_INF] = merged_special[`DP_SP_POS_INF] & ~zero_scale_infinity;
  assign special_d[`DP_SP_NEG_INF] = merged_special[`DP_SP_NEG_INF] & ~zero_scale_infinity;

  assign group_exp_valid = magnitude_active & (special_d == 0);
  assign out_msb_exp_d   = group_exp_valid ? r4_msb_exp : {ANCHOR_W{1'b0}};
  assign norm_exp_d      = group_exp_valid ?
                           (r4_msb_exp - $signed({{(ANCHOR_W - $clog2(MAG_W + 1)){1'b0}}, leading_zeros_d})) :
                           {ANCHOR_W{1'b0}};

  // Stage 5 precision-gated output token registers (3-segment magnitude gating)
  wire                     r4_en;
  wire [     MAG_HI_W-1:0] r5_mag_hi;
  wire [    MAG_MID_W-1:0] r5_mag_mid;
  wire [SCALE_LOW_PAD-1:0] r5_mag_lo;
  wire                     r5_nan;
  wire [              2:0] r5_q_special_lo;

  assign r4_en = rst_n & r4_valid;

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s4_s5_valid (.clock(clock), .rst_n(rst_n), .in_d(r4_valid), .out_q(out_valid));
  dp_lib_DFFE #(.WIDTH(2 + MAG_HI_W + 1 + 1 + 2 * ANCHOR_W))
  ff_s4_s5_token (.clock(clock), .in_en(r4_en), .in_d({r4_mode, magnitude_d[MAG_W-1-:MAG_HI_W], negative_d, special_d[`DP_SP_NAN], out_msb_exp_d, norm_exp_d}), .out_q({r5_mode, r5_mag_hi, out_negative, r5_nan, out_anchor, out_compare_exp}));
  dp_lib_DFFE #(.WIDTH(MAG_MID_W))
  ff_s4_s5_mag_mid (.clock(clock), .in_en(r4_en & ~r4_is_mxfp4), .in_d(magnitude_d[SCALE_LOW_PAD+:MAG_MID_W]), .out_q(r5_mag_mid));
  dp_lib_DFFE #(.WIDTH(SCALE_LOW_PAD + 3))
  ff_s4_s5_q_lo (.clock(clock), .in_en(r4_en & r4_is_q), .in_d({magnitude_d[0+:SCALE_LOW_PAD], special_d[2:0]}), .out_q({r5_mag_lo, r5_q_special_lo}));

  assign out_magnitude = {
    r5_mag_hi,
    (r5_mode != MODE_MXFP4) ? r5_mag_mid : {MAG_MID_W{1'b0}},
    (r5_mode == MODE_Q)     ? r5_mag_lo  : {SCALE_LOW_PAD{1'b0}}
  };
  assign out_special   = {r5_nan, ((r5_mode == MODE_Q) ? r5_q_special_lo : 3'b000)};

endmodule
