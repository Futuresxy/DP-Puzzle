`include "dp_defs.vh"

// Dedicated E16 group (MXFP4/NVFP4/HiF4, v2.0 microarchitecture):
// Two E8 lanes, S1-S3 single-bit mode & gated scale pipeline, S4 two-lane sum/abs, and S5 14x8
// scale multiply, narrow U22 LZD, and 22-FF precision-gated output magnitude (bottom bits hardwired 0).
// Output port contract is 1:1 aligned with dp_group (no redundant out_z subtractor).
// Precision    | S4 S | I  | F | Scale A S | I  | F | Scale B S | I | F | Product S | I  | F
// ------------ | ---- | -- | - | --------- | -- | - | --------- | - | - | --------- | -- | --
// NVFP4/HiF4   | 1    | 10 | 4 | 0         | 10 | 4 | 0         | 2 | 6 | 0         | 12 | 10
// MXFP4        | 1    | 10 | 4 | bypass    | 10 | 4 | unused    | - | - | bypass    | 10 | 4
// S5 output (SM, M = LOCAL_W + 3, default 30): MXFP4 = S1 I10 F(M-10); NVFP4/HiF4 = S1 I12 F(M-12).
module dp_group_e #(
  parameter integer LOCAL_W  = `DP_DEFAULT_LOCAL_W,
  parameter integer MAG_W    = LOCAL_W + 3,
  parameter integer ANCHOR_W = anchor_width(MAG_W)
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

  localparam integer               PAIR_W             = 2 * `DP_MUL_LO + 2;
  localparam integer               LANE_W             = PAIR_W + $clog2(`DP_E_LANES / 2);
  localparam integer               FUSED_W            = LANE_W + `DP_E_GUARD;
  localparam integer               GROUP_W            = FUSED_W + $clog2(`DP_LANES);
  localparam integer               COMPACT_W          = GROUP_W - 1;       // 14 bits
  localparam integer               COEFF_W            = 2 * `DP_SCALE_M;   // 8 bits
  localparam integer               PRODUCT_W          = COMPACT_W + COEFF_W; // 22 bits
  localparam integer               LOW_ZERO_PAD       = MAG_W - PRODUCT_W;
  localparam signed [ANCHOR_W-1:0] MX_MSB_OFFSET      = 9;
  localparam signed [ANCHOR_W-1:0] SCALED_MSB_OFFSET  = 11;

  // ==== Lanes (Stages 1-3) ====
  wire [`DP_LANES*FUSED_W-1:0] lane_group_sum;
  wire [        `DP_LANES-1:0] lane_group_all_negative;
  wire [        `DP_LANES-1:0] lane_group_valid;

  genvar lane_index;
  generate
    for (lane_index = 0; lane_index < `DP_LANES; lane_index = lane_index + 1) begin : g_lane
      dp_lane_e u_lane (
        .clock            (clock),
        .rst_n            (rst_n),
        .in_valid         (in_valid),
        .in_datatype      (in_datatype),
        .in_a             (in_a[lane_index*`DP_LANE_W+:`DP_LANE_W]),
        .in_b             (in_b[lane_index*`DP_LANE_W+:`DP_LANE_W]),
        .in_e1_a          (in_e1_a[lane_index*2+:2]),
        .in_e1_b          (in_e1_b[lane_index*2+:2]),
        .in_e2_a          (in_e2_a[lane_index]),
        .in_e2_b          (in_e2_b[lane_index]),
        .out_valid        (lane_group_valid[lane_index]),
        .out_all_negative (lane_group_all_negative[lane_index]),
        .out_sop          (lane_group_sum[lane_index*FUSED_W+:FUSED_W])
      );
    end
  endgenerate

  // ==== Stages 1-3: Scale Unpack, Gated 4x4 Pair Multiply, and 10-bit MSB Exponent ====
  // After S1 scale unpack, NVFP4 and HiF4 share identical group datapath; 1-bit is_scaled_e suffices.
  wire                               in_is_scaled_e;
  wire                               r1_valid;
  wire                               r2_valid;
  wire                               r3_valid;
  wire                               r4_valid;
  wire                               r1_is_scaled_e;
  wire                               r2_is_scaled_e;
  wire                               r3_is_scaled_e;
  wire                               r4_is_scaled_e;
  wire                               r5_is_scaled_e;

  wire [            `DP_SCALE_M-1:0] scale_a_mag_d;
  wire [            `DP_SCALE_M-1:0] scale_b_mag_d;
  wire signed [       `DP_EXP_W-1:0] scale_a_exp_d;
  wire signed [       `DP_EXP_W-1:0] scale_b_exp_d;
  wire                               scale_a_nan_d;
  wire                               scale_b_nan_d;

  wire [            `DP_SCALE_M-1:0] r1_scale_a_mag;
  wire [            `DP_SCALE_M-1:0] r1_scale_b_mag;
  wire signed [       `DP_EXP_W-1:0] r1_scale_a_exp;
  wire signed [       `DP_EXP_W-1:0] r1_scale_b_exp;
  wire                               r1_scale_nan;

  wire [                COEFF_W-1:0] scale_coeff_d;
  wire [                COEFF_W-1:0] r2_scale_coeff;
  wire [                COEFF_W-1:0] r3_scale_coeff;
  wire [                COEFF_W-1:0] r4_scale_coeff;
  wire signed [`DP_PRODUCT_EXP_W-1:0] scale_exp_sum_d;
  wire signed [`DP_PRODUCT_EXP_W-1:0] r2_scale_exp;
  wire                               r2_scale_nan;
  wire                               r3_scale_nan;
  wire                               r4_scale_nan;

  wire signed [        ANCHOR_W-1:0] msb_exp_d;
  wire signed [        ANCHOR_W-1:0] r3_msb_exp;
  wire signed [        ANCHOR_W-1:0] r4_msb_exp;

  assign in_is_scaled_e = (in_datatype != `DP_DT_MXFP4);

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
  dp_lib_DFFE #(.WIDTH(1 + 2 * `DP_EXP_W + 1))
  ff_s0_s1_scale_exp (.clock(clock), .in_en(rst_n & in_valid), .in_d({in_is_scaled_e, scale_a_exp_d, scale_b_exp_d, (scale_a_nan_d | scale_b_nan_d)}), .out_q({r1_is_scaled_e, r1_scale_a_exp, r1_scale_b_exp, r1_scale_nan}));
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
  dp_lib_DFFE #(.WIDTH(1 + `DP_PRODUCT_EXP_W + 1))
  ff_s1_s2_scale_exp (.clock(clock), .in_en(rst_n & r1_valid), .in_d({r1_is_scaled_e, scale_exp_sum_d, r1_scale_nan}), .out_q({r2_is_scaled_e, r2_scale_exp, r2_scale_nan}));
  dp_lib_DFFE #(.WIDTH(COEFF_W))
  ff_s1_s2_scale_coeff (.clock(clock), .in_en(rst_n & r1_valid & r1_is_scaled_e), .in_d(scale_coeff_d), .out_q(r2_scale_coeff));

  // Stage 3 10-bit container MSB exponent precomputation: scale_exp + (9 for MXFP4, 11 for NVFP4/HiF4)
  assign msb_exp_d = $signed({{(ANCHOR_W - `DP_PRODUCT_EXP_W){r2_scale_exp[`DP_PRODUCT_EXP_W-1]}}, r2_scale_exp}) +
                     (r2_is_scaled_e ? SCALED_MSB_OFFSET : MX_MSB_OFFSET);

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s2_s3_valid (.clock(clock), .rst_n(rst_n), .in_d(r2_valid), .out_q(r3_valid));
  dp_lib_DFFE #(.WIDTH(1 + ANCHOR_W + 1))
  ff_s2_s3_meta (.clock(clock), .in_en(rst_n & r2_valid), .in_d({r2_is_scaled_e, msb_exp_d, r2_scale_nan}), .out_q({r3_is_scaled_e, r3_msb_exp, r3_scale_nan}));
  dp_lib_DFFE #(.WIDTH(COEFF_W))
  ff_s2_s3_scale_coeff (.clock(clock), .in_en(rst_n & r2_valid & r2_is_scaled_e), .in_d(r2_scale_coeff), .out_q(r3_scale_coeff));

  // ==== Stage 4: Two-Lane Sum and Absolute Value Capture ====
  wire signed [GROUP_W-1:0] group_sum;
  wire [       GROUP_W-1:0] abs_group_sum;
  wire                      negative_s4_d;
  wire [     COMPACT_W-1:0] r4_mag14;
  wire                      r4_negative;

  dp_sum_tree #(
    .N (`DP_LANES),
    .W (FUSED_W)
  ) u_group_sop_add (
    .in_values (lane_group_sum),
    .out_sum   (group_sum)
  );

  assign abs_group_sum = group_sum[GROUP_W-1] ? -group_sum : group_sum;
  assign negative_s4_d = group_sum[GROUP_W-1] | ((group_sum == 0) & (&lane_group_all_negative));

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s3_s4_valid (.clock(clock), .rst_n(rst_n), .in_d(r3_valid), .out_q(r4_valid));
  dp_lib_DFFE #(.WIDTH(1 + ANCHOR_W + 1 + COMPACT_W + 1))
  ff_s3_s4_payload (.clock(clock), .in_en(rst_n & r3_valid), .in_d({r3_is_scaled_e, r3_msb_exp, r3_scale_nan, abs_group_sum[COMPACT_W-1:0], negative_s4_d}), .out_q({r4_is_scaled_e, r4_msb_exp, r4_scale_nan, r4_mag14, r4_negative}));
  dp_lib_DFFE #(.WIDTH(COEFF_W))
  ff_s3_s4_scale_coeff (.clock(clock), .in_en(rst_n & r3_valid & r3_is_scaled_e), .in_d(r3_scale_coeff), .out_q(r4_scale_coeff));

  // ==== Stage 5: Gated 14x8 Scale Multiply, Narrow U22 LZD, and 22-FF Group Token ====
  wire                           use_scale_mul;
  wire [          COMPACT_W-1:0] scale_mul_mag;
  wire [            COEFF_W-1:0] scale_mul_coeff;
  wire [          PRODUCT_W-1:0] scale_product;
  wire [          PRODUCT_W-1:0] mag22_d;
  wire [$clog2(PRODUCT_W+1)-1:0] leading_zeros_d;
  wire                           magnitude_active;
  wire                           group_exp_valid;
  wire signed [    ANCHOR_W-1:0] out_msb_exp_d;
  wire signed [    ANCHOR_W-1:0] norm_exp_d;

  assign use_scale_mul   = r4_valid & r4_is_scaled_e;
  assign scale_mul_mag   = use_scale_mul ? r4_mag14       : {COMPACT_W{1'b0}};
  assign scale_mul_coeff = use_scale_mul ? r4_scale_coeff : {COEFF_W{1'b0}};

  dp_scale_multiply u_group_scale_mul (
    .in_magnitude   (scale_mul_mag),
    .in_coefficient (scale_mul_coeff),
    .out_product    (scale_product)
  );

  // NVFP4/HiF4 U22 product and MXFP4 U14<<8 share MSB alignment; narrow U22 LZD covers all E modes
  assign mag22_d = use_scale_mul ? scale_product : {r4_mag14, {COEFF_W{1'b0}}};

  dp_lzd #(
    .W (PRODUCT_W)
  ) u_group_leading_detect (
    .in_magnitude (mag22_d),
    .out_count    (leading_zeros_d),
    .out_active   (magnitude_active)
  );

  assign group_exp_valid = magnitude_active & ~r4_scale_nan;
  assign out_msb_exp_d   = group_exp_valid ? r4_msb_exp : {ANCHOR_W{1'b0}};
  assign norm_exp_d      = group_exp_valid ?
                           (r4_msb_exp - $signed({{(ANCHOR_W - $clog2(PRODUCT_W + 1)){1'b0}}, leading_zeros_d})) :
                           {ANCHOR_W{1'b0}};

  // Stage 5 registers: only 22 FFs for magnitude (8 low FFs gated off in MXFP4; bottom 8b hardwired 0)
  wire [COMPACT_W-1:0] r5_mag_hi14;
  wire [  COEFF_W-1:0] r5_mag_lo8;
  wire                 r5_nan;

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s4_s5_valid (.clock(clock), .rst_n(rst_n), .in_d(r4_valid), .out_q(out_valid));
  dp_lib_DFFE #(.WIDTH(1 + COMPACT_W + 1 + 1 + 2 * ANCHOR_W))
  ff_s4_s5_token (.clock(clock), .in_en(rst_n & r4_valid), .in_d({r4_is_scaled_e, mag22_d[PRODUCT_W-1-:COMPACT_W], r4_negative, r4_scale_nan, out_msb_exp_d, norm_exp_d}), .out_q({r5_is_scaled_e, r5_mag_hi14, out_negative, r5_nan, out_anchor, out_compare_exp}));
  dp_lib_DFFE #(.WIDTH(COEFF_W))
  ff_s4_s5_mag_lo8 (.clock(clock), .in_en(rst_n & r4_valid & r4_is_scaled_e), .in_d(mag22_d[COEFF_W-1:0]), .out_q(r5_mag_lo8));

  assign out_magnitude = {r5_mag_hi14, (r5_is_scaled_e ? r5_mag_lo8 : {COEFF_W{1'b0}}), {LOW_ZERO_PAD{1'b0}}};
  assign out_special   = {`DP_SPECIAL_W{r5_nan}};

endmodule
