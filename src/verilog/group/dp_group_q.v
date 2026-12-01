`include "dp_defs.vh"

// Dedicated Q8 group (MXFP8/MXFP6 with E8M0 scale, v2.0 microarchitecture):
// Two Q4 lanes, S2 common MAX, S3 10-bit container MSB exponent, and S5 two-lane sum, abs,
// adder-free dp_lzd, and group token output (S0 I5 F(LOCAL_W-2), default U30).
// Output port contract is 1:1 aligned with dp_group (no redundant out_z subtractor).
module dp_group_q #(
  parameter integer LOCAL_W    = `DP_DEFAULT_LOCAL_W,
  parameter integer LANE_SOP_W = LOCAL_W + 1 + $clog2(`DP_Q_LANES),
  parameter integer GROUP_W    = LANE_SOP_W + $clog2(`DP_LANES),
  parameter integer MAG_W      = GROUP_W - 1,
  parameter integer ANCHOR_W   = anchor_width(MAG_W)
) (
  // Control and operand inputs
  input  wire                             clock,
  input  wire                             rst_n,
  input  wire                             in_valid,
  input  wire [           `DP_TYPE_W-1:0] in_datatype,
  input  wire [`DP_LANES*`DP_LANE_W-1:0]  in_a,
  input  wire [`DP_LANES*`DP_LANE_W-1:0]  in_b,
  input  wire [          `DP_SCALE_W-1:0] in_scale_a,
  input  wire [          `DP_SCALE_W-1:0] in_scale_b,

  // Stage 5 group token outputs (1:1 aligned with dp_group)
  output wire                             out_valid,
  output wire                             out_negative,
  output wire [                MAG_W-1:0] out_magnitude,
  output wire signed [      ANCHOR_W-1:0] out_anchor,
  output wire signed [      ANCHOR_W-1:0] out_compare_exp,
  output wire [        `DP_SPECIAL_W-1:0] out_special
);

  `include "dp_functions.vh"

  localparam integer Q_MSB_OFFSET = MAG_W - 1 - (LOCAL_W - 2) - 2 * `DP_Q_BIAS;

  // Filter Q-only requests once at group entry
  wire q_request;
  wire r1_valid;
  wire r2_valid;
  wire r3_valid;
  wire r4_valid;

  assign q_request = in_valid &
                     (in_datatype >= `DP_DT_MX8_E4M3) &
                     (in_datatype <= `DP_DT_MX6_E2M3);

  // ==== Lanes & Stage 2 Common Group Exponent MAX ====
  wire [       `DP_LANES*LANE_SOP_W-1:0] lane_group_sum;
  wire [`DP_LANES*(`DP_Q_EXP_W+2)-1:0]   lane_max_candidates;
  wire [                  `DP_LANES-1:0] lane_max_active;
  wire [                  `DP_LANES-1:0] lane_group_valid;
  wire [                  `DP_LANES-1:0] lane_group_all_negative;
  wire [    `DP_LANES*`DP_SPECIAL_W-1:0] lane_group_special;
  wire signed [         `DP_Q_EXP_W+1:0] group_prod_exp_max;
  wire                                   max_active;

  genvar lane_index;
  generate
    for (lane_index = 0; lane_index < `DP_LANES; lane_index = lane_index + 1) begin : g_lane
      wire [`DP_Q_EXP_W:0] candidate;

      dp_lane_q #(
        .LOCAL_W (LOCAL_W)
      ) u_lane (
        .clock                (clock),
        .rst_n                (rst_n),
        .in_valid             (q_request),
        .in_datatype          (in_datatype),
        .in_a                 (in_a[lane_index*`DP_LANE_W+:`DP_LANE_W]),
        .in_b                 (in_b[lane_index*`DP_LANE_W+:`DP_LANE_W]),
        .out_candidate        (candidate),
        .out_candidate_active (lane_max_active[lane_index]),
        .in_group_max         (group_prod_exp_max[`DP_Q_EXP_W:0]),
        .out_valid            (lane_group_valid[lane_index]),
        .out_sop              (lane_group_sum[lane_index*LANE_SOP_W+:LANE_SOP_W]),
        .out_special          (lane_group_special[lane_index*`DP_SPECIAL_W+:`DP_SPECIAL_W]),
        .out_all_negative     (lane_group_all_negative[lane_index])
      );

      assign lane_max_candidates[lane_index*(`DP_Q_EXP_W+2)+:`DP_Q_EXP_W+2] = {1'b0, candidate};
    end
  endgenerate

  dp_max_tree #(
    .N (`DP_LANES),
    .W (`DP_Q_EXP_W + 2)
  ) u_group_exponent_max (
    .in_values  (lane_max_candidates),
    .in_active  (lane_max_active),
    .out_max    (group_prod_exp_max),
    .out_active (max_active)
  );

  // ==== Stages 1-4: E8M0 Scale Exponent and Container MSB Exponent Pipeline ====
  wire signed [        `DP_EXP_W-1:0] scale_a_exp_d;
  wire signed [        `DP_EXP_W-1:0] scale_b_exp_d;
  wire signed [        `DP_EXP_W-1:0] r1_scale_a_exp;
  wire signed [        `DP_EXP_W-1:0] r1_scale_b_exp;
  wire                                r1_scale_nan;
  wire signed [`DP_PRODUCT_EXP_W-1:0] scale_exp_sum_d;
  wire signed [`DP_PRODUCT_EXP_W-1:0] r2_scale_exp;
  wire [               `DP_Q_EXP_W:0] r2_prod_exp_max;
  wire                                r2_scale_nan;
  wire signed [         ANCHOR_W-1:0] msb_exp_d;
  wire signed [         ANCHOR_W-1:0] r3_msb_exp;
  wire signed [         ANCHOR_W-1:0] r4_msb_exp;
  wire                                r3_scale_nan;
  wire                                r4_scale_nan;

  assign scale_a_exp_d = in_scale_a - `DP_SCALE_BIAS;
  assign scale_b_exp_d = in_scale_b - `DP_SCALE_BIAS;

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s0_s1_valid (.clock(clock), .rst_n(rst_n), .in_d(q_request), .out_q(r1_valid));
  dp_lib_DFFE #(.WIDTH(2 * `DP_EXP_W + 1))
  ff_s0_s1_scale (.clock(clock), .in_en(rst_n & q_request), .in_d({scale_a_exp_d, scale_b_exp_d, ((&in_scale_a) | (&in_scale_b))}), .out_q({r1_scale_a_exp, r1_scale_b_exp, r1_scale_nan}));

  assign scale_exp_sum_d = $signed({r1_scale_a_exp[`DP_EXP_W-1], r1_scale_a_exp}) +
                           $signed({r1_scale_b_exp[`DP_EXP_W-1], r1_scale_b_exp});

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s1_s2_valid (.clock(clock), .rst_n(rst_n), .in_d(r1_valid), .out_q(r2_valid));
  dp_lib_DFFE #(.WIDTH(`DP_PRODUCT_EXP_W + `DP_Q_EXP_W + 1 + 1))
  ff_s1_s2_scale (.clock(clock), .in_en(rst_n & r1_valid), .in_d({scale_exp_sum_d, group_prod_exp_max[`DP_Q_EXP_W:0], r1_scale_nan}), .out_q({r2_scale_exp, r2_prod_exp_max, r2_scale_nan}));

  assign msb_exp_d = $signed({{(ANCHOR_W - `DP_Q_EXP_W - 1){1'b0}}, r2_prod_exp_max}) +
                     $signed({{(ANCHOR_W - `DP_PRODUCT_EXP_W){r2_scale_exp[`DP_PRODUCT_EXP_W-1]}}, r2_scale_exp}) +
                     $signed(Q_MSB_OFFSET[ANCHOR_W-1:0]);

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s2_s3_valid (.clock(clock), .rst_n(rst_n), .in_d(r2_valid), .out_q(r3_valid));
  dp_lib_DFFE #(.WIDTH(ANCHOR_W + 1))
  ff_s2_s3_msb_exp (.clock(clock), .in_en(rst_n & r2_valid), .in_d({msb_exp_d, r2_scale_nan}), .out_q({r3_msb_exp, r3_scale_nan}));

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s3_s4_valid (.clock(clock), .rst_n(rst_n), .in_d(r3_valid), .out_q(r4_valid));
  dp_lib_DFFE #(.WIDTH(ANCHOR_W + 1))
  ff_s3_s4_msb_exp (.clock(clock), .in_en(rst_n & r3_valid), .in_d({r3_msb_exp, r3_scale_nan}), .out_q({r4_msb_exp, r4_scale_nan}));

  // ==== Stage 5: Two-Lane Reduction, Abs, LZD, and Group Token Output ====
  wire signed [      GROUP_W-1:0] group_sum;
  wire [             GROUP_W-1:0] abs_group_sum;
  wire [               MAG_W-1:0] magnitude_d;
  wire                            negative_d;
  wire [       `DP_SPECIAL_W-1:0] merged_special;
  wire                            zero_scale_infinity;
  wire [       `DP_SPECIAL_W-1:0] special_d;
  wire [    $clog2(MAG_W+1)-1:0]  leading_zeros_d;
  wire                            magnitude_active;
  wire                            group_exp_valid;
  wire signed [     ANCHOR_W-1:0] out_msb_exp_d;
  wire signed [     ANCHOR_W-1:0] norm_exp_d;

  dp_sum_tree #(
    .N (`DP_LANES),
    .W (LANE_SOP_W)
  ) u_group_sop_add (
    .in_values (lane_group_sum),
    .out_sum   (group_sum)
  );

  assign abs_group_sum             = group_sum[GROUP_W-1] ? -group_sum : group_sum;
  assign magnitude_d               = abs_group_sum[MAG_W-1:0];
  assign negative_d                = group_sum[GROUP_W-1] | ((group_sum == 0) & (&lane_group_all_negative));
  assign merged_special            = merge_special(lane_group_special[0+:`DP_SPECIAL_W],
                                                   lane_group_special[`DP_SPECIAL_W+:`DP_SPECIAL_W]);
  assign zero_scale_infinity       = r4_scale_nan &
                                     (merged_special[`DP_SP_POS_INF] | merged_special[`DP_SP_NEG_INF]);
  assign special_d[`DP_SP_NAN]     = merged_special[`DP_SP_NAN]     | r4_scale_nan;
  assign special_d[`DP_SP_INVALID] = merged_special[`DP_SP_INVALID] | zero_scale_infinity;
  assign special_d[`DP_SP_POS_INF] = merged_special[`DP_SP_POS_INF] & ~zero_scale_infinity;
  assign special_d[`DP_SP_NEG_INF] = merged_special[`DP_SP_NEG_INF] & ~zero_scale_infinity;

  dp_lzd #(
    .W (MAG_W)
  ) u_group_leading_detect (
    .in_magnitude (magnitude_d),
    .out_count    (leading_zeros_d),
    .out_active   (magnitude_active)
  );

  assign group_exp_valid = magnitude_active & (special_d == 0);
  assign out_msb_exp_d   = group_exp_valid ? r4_msb_exp : {ANCHOR_W{1'b0}};
  assign norm_exp_d      = group_exp_valid ?
                           (r4_msb_exp - $signed({{(ANCHOR_W - $clog2(MAG_W + 1)){1'b0}}, leading_zeros_d})) :
                           {ANCHOR_W{1'b0}};

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s4_s5_valid (.clock(clock), .rst_n(rst_n), .in_d(r4_valid), .out_q(out_valid));
  dp_lib_DFFE #(.WIDTH(MAG_W + 1 + 2 * ANCHOR_W + `DP_SPECIAL_W))
  ff_s4_s5_token (.clock(clock), .in_en(rst_n & r4_valid), .in_d({magnitude_d, negative_d, out_msb_exp_d, norm_exp_d, special_d}), .out_q({out_magnitude, out_negative, out_anchor, out_compare_exp, out_special}));

endmodule
