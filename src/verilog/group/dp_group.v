`include "dp_defs.vh"

// Multi-precision group (T2/H4/Q8/E16): two dp_lane instances, block-scale unpack/multiply,
// S3 10-bit container MSB exponent precomputation, and S5 group sum, abs, 14x8 scale multiply, and LZD.
// Synchronous active-low reset clears valid bits only; disabled payload registers hold.
//
// Stage 5 output magnitude (unsigned, P = LOCAL_W - 2, default 25 -> MAG_W = 30):
// Precision     | S | I  | F
// ------------- | - | -- | ----
// TF32          | 0 | 3  | P+2
// FP16 / BF16   | 0 | 4  | P+1
// MXFP8 / MXFP6 | 0 | 5  | P
// MXFP4         | 0 | 10 | P-5
// NVFP4 / HiF4  | 0 | 12 | P-7
// INT8          | 0 | 18 | P-13
module dp_group #(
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
  input  wire [`DP_TYPE_W-1:0]            in_datatype,

  // Packed 2-lane operands, block scales, and HiF4 shared exponents
  input  wire [`DP_LANES*`DP_LANE_W-1:0]  in_a,
  input  wire [`DP_LANES*`DP_LANE_W-1:0]  in_b,
  input  wire [`DP_SCALE_W-1:0]           in_scale_a,
  input  wire [`DP_SCALE_W-1:0]           in_scale_b,
  input  wire [`DP_SCALE_TYPE_W-1:0]      in_scale_datatype,
  input  wire [3:0]                       in_e1_a,
  input  wire [3:0]                       in_e1_b,
  input  wire [1:0]                       in_e2_a,
  input  wire [1:0]                       in_e2_b,

  // Stage 5 group token outputs: out_anchor is container MSB exponent, out_compare_exp is LZD-normalized
  output wire                             out_valid,
  output wire                             out_negative,
  output wire                             out_finite_nonzero,
  output wire [MAG_W-1:0]                 out_magnitude,
  output wire signed [ANCHOR_W-1:0]       out_anchor,
  output wire signed [ANCHOR_W-1:0]       out_compare_exp,
  output wire [`DP_SPECIAL_W-1:0]         out_special
);

  `include "dp_functions.vh"

  localparam integer COEFF_W         = 2 * `DP_SCALE_M;
  localparam integer SCALE_MAG_W     = `DP_SCALE_SOP_W - 1;
  localparam integer STRUCTURAL_DROP = GROUP_W - `DP_SCALE_SOP_W;
  localparam integer SCALE_PRODUCT_W = SCALE_MAG_W + COEFF_W;
  localparam integer SCALE_LOW_PAD   = MAG_W - SCALE_PRODUCT_W;
  localparam integer E_LOW_PAD       = (LOCAL_W + 1) - (`DP_E_PAIR_W + `DP_E_GUARD);
  localparam integer MAG_HI_W        = MAG_W - E_LOW_PAD;
  localparam integer MAG_MID_W       = E_LOW_PAD - SCALE_LOW_PAD;

  // Format-constant coordinate offsets: MAG_W - 1 - F_group - 2*element_bias (independent of LOCAL_W)
  localparam signed [ANCHOR_W-1:0] COORD_OFFSET_TF32     = -252;
  localparam signed [ANCHOR_W-1:0] COORD_OFFSET_BF16     = -251;
  localparam signed [ANCHOR_W-1:0] COORD_OFFSET_FP16     = -27;
  localparam signed [ANCHOR_W-1:0] COORD_OFFSET_Q        = -26;
  localparam signed [ANCHOR_W-1:0] COORD_OFFSET_MXFP4    = 9;
  localparam signed [ANCHOR_W-1:0] COORD_OFFSET_SCALED_E = 11;

  // ==== Lanes & Stage 2 Common Group Product-Exponent MAX ====
  wire [`DP_LANES*LANE_SOP_W-1:0]            lane_group_sum;
  localparam integer CANDIDATES = `DP_LANES * `DP_Q_LANES;
  localparam integer CANDIDATE_W = `DP_PRODUCT_EXP_W + 1;

  wire [CANDIDATES*CANDIDATE_W-1:0]           lane_exponent_max_candidates;
  wire [CANDIDATES-1:0]                       lane_exponent_max_active;
  wire [CANDIDATES-1:0]                       exponent_max_select;
  wire [`DP_LANES-1:0]                       lane_group_all_negative;
  wire [`DP_LANES-1:0]                       lane_group_valid;
  wire [`DP_LANES*`DP_SPECIAL_W-1:0]         lane_group_special;
  wire signed [`DP_PRODUCT_EXP_W:0]          group_prod_exp_max;

  genvar lane_index;
  generate
    for (lane_index = 0; lane_index < `DP_LANES; lane_index = lane_index + 1) begin : g_lane
      wire [`DP_SPECIAL_W-1:0]     special_value;

      dp_lane #(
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
        .out_candidates       (lane_exponent_max_candidates[lane_index*`DP_Q_LANES*CANDIDATE_W+:`DP_Q_LANES*CANDIDATE_W]),
        .out_candidate_active (lane_exponent_max_active[lane_index*`DP_Q_LANES+:`DP_Q_LANES]),
        .in_group_max         (group_prod_exp_max[`DP_PRODUCT_EXP_W-1:0]),
        .out_valid            (lane_group_valid[lane_index]),
        .out_sop              (lane_group_sum[lane_index*LANE_SOP_W+:LANE_SOP_W]),
        .out_special          (special_value),
        .out_all_negative     (lane_group_all_negative[lane_index])
      );

      assign lane_group_special[lane_index*`DP_SPECIAL_W+:`DP_SPECIAL_W]                         = special_value;
    end
  endgenerate

  dp_max_select #(
    .N (CANDIDATES),
    .W (CANDIDATE_W)
  ) u_group_exponent_max (
    .in_values  (lane_exponent_max_candidates),
    .in_active  (lane_exponent_max_active),
    .out_select (exponent_max_select)
  );

  dp_lib_onehot_mux #(.N(CANDIDATES), .W(CANDIDATE_W)) u_exponent_max_value (
    .in_select (exponent_max_select),
    .in_data   (lane_exponent_max_candidates),
    .out_data  (group_prod_exp_max)
  );

  // ==== Stage 1: Block-Scale Unpack and Precision-Gated Capture ====
  wire                  s0_has_scale;
  wire                  s0_is_scaled_e;
  wire [`DP_SCALE_M-1:0] scale_a_mag_d;
  wire [`DP_SCALE_M-1:0] scale_b_mag_d;
  wire [`DP_EXP_W-1:0]  scale_a_exp_d;
  wire [`DP_EXP_W-1:0]  scale_b_exp_d;
  wire                  scale_a_nan_d;
  wire                  scale_b_nan_d;

  assign s0_has_scale   = (in_scale_datatype != `DP_SC_NONE);
  assign s0_is_scaled_e = (in_datatype == `DP_DT_NVFP4) | (in_datatype == `DP_DT_HIF4);

  dp_scale_unpack #(.UNBIASED_EXPONENT(1)) u_scale_unpack_a (
    .in_data       (in_scale_a),
    .in_datatype   (in_scale_datatype),
    .out_magnitude (scale_a_mag_d),
    .out_exponent  (scale_a_exp_d),
    .out_nan       (scale_a_nan_d)
  );

  dp_scale_unpack #(.UNBIASED_EXPONENT(1)) u_scale_unpack_b (
    .in_data       (in_scale_b),
    .in_datatype   (in_scale_datatype),
    .out_magnitude (scale_b_mag_d),
    .out_exponent  (scale_b_exp_d),
    .out_nan       (scale_b_nan_d)
  );

  // Stage 1 registers (scale exp gated for SC_NONE; scale mag gated except NVFP4/HiF4)
  wire                   s0_en;
  wire                   r1_valid;
  wire [`DP_TYPE_W-1:0]  r1_datatype;
  wire                   r1_has_scale;
  wire [`DP_SCALE_M-1:0] r1_scale_a_mag;
  wire [`DP_SCALE_M-1:0] r1_scale_b_mag;
  wire [`DP_EXP_W-1:0]   r1_scale_a_exp;
  wire [`DP_EXP_W-1:0]   r1_scale_b_exp;
  wire                   r1_scale_nan_raw;

  assign s0_en = rst_n & in_valid;

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s0_s1_valid (.clock(clock), .rst_n(rst_n), .in_d(in_valid), .out_q(r1_valid));
  dp_lib_DFFE #(.WIDTH(`DP_TYPE_W + 1))
  ff_s0_s1_ctrl (.clock(clock), .in_en(s0_en), .in_d({in_datatype, s0_has_scale}), .out_q({r1_datatype, r1_has_scale}));
  dp_lib_DFFE #(.WIDTH(2 * `DP_SCALE_M))
  ff_s0_s1_scale_mag (.clock(clock), .in_en(s0_en & s0_is_scaled_e), .in_d({scale_a_mag_d, scale_b_mag_d}), .out_q({r1_scale_a_mag, r1_scale_b_mag}));
  dp_lib_DFFE #(.WIDTH(2 * `DP_EXP_W + 1))
  ff_s0_s1_scale_exp (.clock(clock), .in_en(s0_en & s0_has_scale), .in_d({scale_a_exp_d, scale_b_exp_d, (scale_a_nan_d | scale_b_nan_d)}), .out_q({r1_scale_a_exp, r1_scale_b_exp, r1_scale_nan_raw}));

  // ==== Stage 2: Scale Coefficient Multiply (NVFP4/HiF4 Only) and Exponent Sum ====
  wire                         r1_is_e;
  wire                         r1_is_scaled_e;
  wire                         r1_is_int8;
  wire                         r1_scale_nan;
  wire [COEFF_W-1:0]           scale_coeff_d;
  wire [`DP_PRODUCT_EXP_W-1:0] scale_exp_sum_d;

  assign r1_is_e        = (r1_datatype == `DP_DT_MXFP4) | (r1_datatype == `DP_DT_NVFP4) | (r1_datatype == `DP_DT_HIF4);
  assign r1_is_scaled_e = (r1_datatype == `DP_DT_NVFP4) | (r1_datatype == `DP_DT_HIF4);
  assign r1_is_int8     = (r1_datatype == `DP_DT_INT8);
  assign r1_scale_nan   = r1_has_scale & r1_scale_nan_raw;

  dp_mul_unsigned #(.A_W(`DP_SCALE_M), .B_W(`DP_SCALE_M)) u_scale_pair_mul (
    .in_a        (r1_is_scaled_e ? r1_scale_a_mag : {`DP_SCALE_M{1'b0}}),
    .in_b        (r1_is_scaled_e ? r1_scale_b_mag : {`DP_SCALE_M{1'b0}}),
    .out_product (scale_coeff_d)
  );
  // unbias scale exp add signed
  assign scale_exp_sum_d = {r1_scale_a_exp[`DP_EXP_W-1], r1_scale_a_exp} +
                           {r1_scale_b_exp[`DP_EXP_W-1], r1_scale_b_exp};

  // Stage 2 registers
  wire                         r1_en;
  wire                         r2_valid;
  wire [`DP_TYPE_W-1:0]        r2_datatype;
  wire                         r2_has_scale;
  wire                         r2_scale_nan;
  wire [COEFF_W-1:0]           r2_scale_coeff;
  wire [`DP_PRODUCT_EXP_W-1:0] r2_scale_exp;
  wire [`DP_PRODUCT_EXP_W-1:0] r2_prod_exp_max;

  assign r1_en = rst_n & r1_valid;

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s1_s2_valid (.clock(clock), .rst_n(rst_n), .in_d(r1_valid), .out_q(r2_valid));
  dp_lib_DFFE #(.WIDTH(`DP_TYPE_W + 2))
  ff_s1_s2_ctrl (.clock(clock), .in_en(r1_en), .in_d({r1_datatype, r1_has_scale, r1_scale_nan}), .out_q({r2_datatype, r2_has_scale, r2_scale_nan}));
  dp_lib_DFFE #(.WIDTH(COEFF_W))
  ff_s1_s2_scale_coeff (.clock(clock), .in_en(r1_en & r1_is_scaled_e), .in_d(scale_coeff_d), .out_q(r2_scale_coeff));
  dp_lib_DFFE #(.WIDTH(`DP_PRODUCT_EXP_W))
  ff_s1_s2_scale_exp (.clock(clock), .in_en(r1_en & r1_has_scale), .in_d(scale_exp_sum_d), .out_q(r2_scale_exp));
  dp_lib_DFFE #(.WIDTH(`DP_PRODUCT_EXP_W))
  ff_s1_s2_prod_exp_max (.clock(clock), .in_en(r1_en & ~r1_is_e & ~r1_is_int8), .in_d(group_prod_exp_max[`DP_PRODUCT_EXP_W-1:0]), .out_q(r2_prod_exp_max));

  // ==== Stage 3: Container MSB Exponent Precomputation ====
  // Container MSB exponent = group_prod_exp_max (0 for E) + scale_exp_sum + format coordinate offset
  wire                        r2_is_tf32;
  wire                        r2_is_fp16;
  wire                        r2_is_bf16;
  wire                        r2_is_mxfp4;
  wire                        r2_is_scaled_e;
  wire                        r2_is_e;
  wire                        r2_is_int8;
  wire signed [ANCHOR_W-1:0]  r2_coord_exp_offset;
  wire signed [ANCHOR_W-1:0]  msb_exp_d;

  assign r2_is_tf32          = (r2_datatype == `DP_DT_TF32);
  assign r2_is_fp16          = (r2_datatype == `DP_DT_FP16);
  assign r2_is_bf16          = (r2_datatype == `DP_DT_BF16);
  assign r2_is_mxfp4         = (r2_datatype == `DP_DT_MXFP4);
  assign r2_is_scaled_e      = (r2_datatype == `DP_DT_NVFP4) | (r2_datatype == `DP_DT_HIF4);
  assign r2_is_e             = r2_is_mxfp4 | r2_is_scaled_e;
  assign r2_is_int8          = (r2_datatype == `DP_DT_INT8);

  assign r2_coord_exp_offset = r2_is_tf32     ? COORD_OFFSET_TF32 :
                               r2_is_bf16     ? COORD_OFFSET_BF16 :
                               r2_is_fp16     ? COORD_OFFSET_FP16 :
                               r2_is_mxfp4    ? COORD_OFFSET_MXFP4 :
                               r2_is_scaled_e ? COORD_OFFSET_SCALED_E :
                                                COORD_OFFSET_Q;

  assign msb_exp_d =
    (r2_is_e      ? {ANCHOR_W{1'b0}} : $signed({{(ANCHOR_W - `DP_PRODUCT_EXP_W){1'b0}}, r2_prod_exp_max})) +
    (r2_has_scale ? $signed({{(ANCHOR_W - `DP_PRODUCT_EXP_W){r2_scale_exp[`DP_PRODUCT_EXP_W-1]}}, r2_scale_exp}) : {ANCHOR_W{1'b0}}) +
    r2_coord_exp_offset;

  // Stage 3 registers
  wire                       r2_en;
  wire                       r3_valid;
  wire [`DP_TYPE_W-1:0]      r3_datatype;
  wire                       r3_scale_nan;
  wire [COEFF_W-1:0]         r3_scale_coeff;
  wire signed [ANCHOR_W-1:0] r3_msb_exp;

  assign r2_en = rst_n & r2_valid;

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s2_s3_valid (.clock(clock), .rst_n(rst_n), .in_d(r2_valid), .out_q(r3_valid));
  dp_lib_DFFE #(.WIDTH(`DP_TYPE_W + 1))
  ff_s2_s3_ctrl (.clock(clock), .in_en(r2_en), .in_d({r2_datatype, r2_scale_nan}), .out_q({r3_datatype, r3_scale_nan}));
  dp_lib_DFFE #(.WIDTH(COEFF_W))
  ff_s2_s3_scale_coeff (.clock(clock), .in_en(r2_en & r2_is_scaled_e), .in_d(r2_scale_coeff), .out_q(r3_scale_coeff));
  dp_lib_DFFE #(.WIDTH(ANCHOR_W))
  ff_s2_s3_msb_exp (.clock(clock), .in_en(r2_en & ~r2_is_int8), .in_d(msb_exp_d), .out_q(r3_msb_exp));

  // ==== Stage 4: Sideband Alignment Registers ====
  wire                       r3_en;
  wire                       r3_is_scaled_e;
  wire                       r3_is_int8;
  wire                       r4_valid;
  wire [`DP_TYPE_W-1:0]      r4_datatype;
  wire                       r4_scale_nan;
  wire [COEFF_W-1:0]         r4_scale_coeff;
  wire signed [ANCHOR_W-1:0] r4_msb_exp;

  assign r3_en          = rst_n & r3_valid;
  assign r3_is_scaled_e = (r3_datatype == `DP_DT_NVFP4) | (r3_datatype == `DP_DT_HIF4);
  assign r3_is_int8     = (r3_datatype == `DP_DT_INT8);

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s3_s4_valid (.clock(clock), .rst_n(rst_n), .in_d(r3_valid), .out_q(r4_valid));
  dp_lib_DFFE #(.WIDTH(`DP_TYPE_W + 1))
  ff_s3_s4_ctrl (.clock(clock), .in_en(r3_en), .in_d({r3_datatype, r3_scale_nan}), .out_q({r4_datatype, r4_scale_nan}));
  dp_lib_DFFE #(.WIDTH(COEFF_W))
  ff_s3_s4_scale_coeff (.clock(clock), .in_en(r3_en & r3_is_scaled_e), .in_d(r3_scale_coeff), .out_q(r4_scale_coeff));
  dp_lib_DFFE #(.WIDTH(ANCHOR_W))
  ff_s3_s4_msb_exp (.clock(clock), .in_en(r3_en & ~r3_is_int8), .in_d(r3_msb_exp), .out_q(r4_msb_exp));

  // ==== Stage 5: Two-Lane Sum, Abs, 14x8 Scale Multiply, LZD, and Group Token ====
  wire                       r4_is_mxfp4;
  wire                       r4_is_scaled_e;
  wire                       r4_is_e;
  wire                       r4_is_int8;
  wire signed [GROUP_W-1:0]  group_sum;
  wire                       use_scale_mul;
  wire                       group_negative;
  wire [GROUP_W-1:0]         abs_group_sum;
  wire [SCALE_MAG_W-1:0]     scale_mul_mag;
  wire [COEFF_W-1:0]         scale_mul_coeff;
  wire [SCALE_PRODUCT_W-1:0] scale_product;
  wire [MAG_W-1:0]           magnitude_d;
  wire                       negative_d;
  wire [$clog2(MAG_W+1)-1:0] leading_zeros_d;
  wire                       magnitude_active;

  assign r4_is_mxfp4    = (r4_datatype == `DP_DT_MXFP4);
  assign r4_is_scaled_e = (r4_datatype == `DP_DT_NVFP4) | (r4_datatype == `DP_DT_HIF4);
  assign r4_is_e        = r4_is_mxfp4 | r4_is_scaled_e;
  assign r4_is_int8     = (r4_datatype == `DP_DT_INT8);

  wire [GROUP_W-1:0]         lane0_extended;
  wire [GROUP_W-1:0]         lane1_extended;
  wire [`DP_SCALE_SOP_W-1:0] scaled_sum;
  wire [SCALE_MAG_W-1:0]     abs_scaled_sum;
  wire [MAG_W-1:0]           scaled_magnitude;
  wire [$clog2(MAG_W+1)-1:0] unscaled_leading_zeros;
  wire [$clog2(MAG_W+1)-1:0] scaled_leading_zeros;
  wire                       unscaled_active;
  wire                       scaled_active;

  assign lane0_extended = {lane_group_sum[LANE_SOP_W-1], lane_group_sum[0+:LANE_SOP_W]};
  assign lane1_extended = {lane_group_sum[2*LANE_SOP_W-1], lane_group_sum[LANE_SOP_W+:LANE_SOP_W]};

  dp_fast_add #(.W(GROUP_W)) u_group_sop_add (
    .in_a     (lane0_extended),
    .in_b     (lane1_extended),
    .in_carry (1'b0),
    .out_sum  (group_sum)
  );

  // Scaled E lane sums have STRUCTURAL_DROP constant-zero low bits. Sum just the
  // significant signed slice so the scale multiplier sees a short carry path.
  dp_fast_add #(.W(`DP_SCALE_SOP_W)) u_group_scaled_sop_add (
    .in_a     (lane0_extended[STRUCTURAL_DROP+:`DP_SCALE_SOP_W]),
    .in_b     (lane1_extended[STRUCTURAL_DROP+:`DP_SCALE_SOP_W]),
    .in_carry (1'b0),
    .out_sum  (scaled_sum)
  );

  assign group_negative    = group_sum[GROUP_W-1];
  assign abs_group_sum[0]  = group_sum[0];
  assign abs_scaled_sum[0] = scaled_sum[0];

  genvar magnitude_index;
  for (magnitude_index = 1; magnitude_index < GROUP_W; magnitude_index = magnitude_index + 1) begin : g_abs
    assign abs_group_sum[magnitude_index] = group_sum[magnitude_index] ^
      (group_negative & (|group_sum[magnitude_index-1:0]));
    if (magnitude_index < SCALE_MAG_W) begin : g_scaled_abs
      assign abs_scaled_sum[magnitude_index] = scaled_sum[magnitude_index] ^
        (scaled_sum[`DP_SCALE_SOP_W-1] & (|scaled_sum[magnitude_index-1:0]));
    end
  end

  assign use_scale_mul    = r4_is_scaled_e & r4_valid;
  assign scale_mul_mag    = {SCALE_MAG_W{use_scale_mul}} & abs_scaled_sum;
  assign scale_mul_coeff  = {COEFF_W{use_scale_mul}} & r4_scale_coeff;

  dp_scale_multiply #(.FAST(1)) u_group_scale_mul (
    .in_magnitude   (scale_mul_mag),
    .in_coefficient (scale_mul_coeff),
    .out_product    (scale_product)
  );

  assign scaled_magnitude = {scale_product, {SCALE_LOW_PAD{1'b0}}};
  assign magnitude_d      = use_scale_mul ? scaled_magnitude : abs_group_sum[MAG_W-1:0];
  assign negative_d       = group_negative | ((group_sum == 0) & (&lane_group_all_negative));

  dp_lzd #(.W(MAG_W)) u_unscaled_leading_detect (
    .in_magnitude (abs_group_sum[MAG_W-1:0]),
    .out_count    (unscaled_leading_zeros),
    .out_active   (unscaled_active)
  );

  dp_lzd #(.W(SCALE_PRODUCT_W), .COUNT_W($clog2(MAG_W+1))) u_scaled_leading_detect (
    .in_magnitude (scale_product),
    .out_count    (scaled_leading_zeros),
    .out_active   (scaled_active)
  );

  assign leading_zeros_d  = use_scale_mul ? scaled_leading_zeros : unscaled_leading_zeros;
  assign magnitude_active = use_scale_mul ? scaled_active : unscaled_active;

  // Merge 2-bit lane specials via bitwise OR and absorb scale NaN as 2'b11
  wire [`DP_SPECIAL_W-1:0]  lane0_special;
  wire [`DP_SPECIAL_W-1:0]  lane1_special;
  wire [`DP_SPECIAL_W-1:0]  special_d;
  wire                      group_exp_valid;
  wire signed [ANCHOR_W-1:0] out_msb_exp_d;
  wire signed [ANCHOR_W-1:0] norm_exp_d;
  wire signed [ANCHOR_W-1:0] unmasked_norm_exp;

  assign lane0_special = lane_group_special[0+:`DP_SPECIAL_W];
  assign lane1_special = lane_group_special[`DP_SPECIAL_W+:`DP_SPECIAL_W];
  assign special_d     = lane0_special | lane1_special | {`DP_SPECIAL_W{r4_scale_nan}};

  // Container MSB exponent drives S6 bidirectional shift (A_raw - E_max); norm_exp drives S6 E_max selection
  assign group_exp_valid = magnitude_active & (special_d == 0) & ~r4_is_int8;
  assign out_msb_exp_d   = group_exp_valid ? r4_msb_exp : {ANCHOR_W{1'b0}};
  assign norm_exp_d      = group_exp_valid ? unmasked_norm_exp : {ANCHOR_W{1'b0}};

  dp_fast_add #(.W(ANCHOR_W)) u_normalized_exponent (
    .in_a     (r4_msb_exp),
    .in_b     (~{{(ANCHOR_W-$clog2(MAG_W+1)){1'b0}}, leading_zeros_d}),
    .in_carry (1'b1),
    .out_sum  (unmasked_norm_exp)
  );

  // Stage 5 precision-gated output token registers
  wire                       r4_en;
  wire [MAG_HI_W-1:0]        r5_mag_hi;
  wire [MAG_MID_W-1:0]       r5_mag_mid;
  wire [SCALE_LOW_PAD-1:0]   r5_mag_lo;
  wire signed [ANCHOR_W-1:0] r5_msb_exp_raw;
  wire signed [ANCHOR_W-1:0] r5_norm_exp_raw;
  wire [`DP_SPECIAL_W-1:0]   r5_special_raw;
  wire                       r5_is_mxfp4;
  wire                       r5_is_e_or_int8;
  wire                       r5_is_int8;

  assign r4_en = rst_n & r4_valid;

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s4_s5_out_valid (.clock(clock), .rst_n(rst_n), .in_d(r4_valid), .out_q(out_valid));
  dp_lib_DFFE #(.WIDTH(MAG_HI_W))
  ff_s4_s5_mag_hi (.clock(clock), .in_en(r4_en), .in_d(magnitude_d[MAG_W-1:E_LOW_PAD]), .out_q(r5_mag_hi));
  dp_lib_DFFE #(.WIDTH(MAG_MID_W))
  ff_s4_s5_mag_mid (.clock(clock), .in_en(r4_en & ~r4_is_mxfp4), .in_d(magnitude_d[E_LOW_PAD-1:SCALE_LOW_PAD]), .out_q(r5_mag_mid));
  dp_lib_DFFE #(.WIDTH(SCALE_LOW_PAD))
  ff_s4_s5_mag_lo (.clock(clock), .in_en(r4_en & ~r4_is_e & ~r4_is_int8), .in_d(magnitude_d[SCALE_LOW_PAD-1:0]), .out_q(r5_mag_lo));
  dp_lib_DFFE #(.WIDTH(1 + 2 * ANCHOR_W + `DP_SPECIAL_W))
  ff_s4_s5_float_meta (.clock(clock), .in_en(r4_en & ~r4_is_int8), .in_d({group_exp_valid, out_msb_exp_d, norm_exp_d, special_d}), .out_q({out_finite_nonzero, r5_msb_exp_raw, r5_norm_exp_raw, r5_special_raw}));
  dp_lib_DFFE #(.WIDTH(4))
  ff_s4_s5_flags (.clock(clock), .in_en(r4_en), .in_d({negative_d, r4_is_mxfp4, (r4_is_e | r4_is_int8), r4_is_int8}), .out_q({out_negative, r5_is_mxfp4, r5_is_e_or_int8, r5_is_int8}));

  assign out_magnitude   = {
    r5_mag_hi,
    ~r5_is_mxfp4     ? r5_mag_mid : {MAG_MID_W{1'b0}},
    ~r5_is_e_or_int8 ? r5_mag_lo  : {SCALE_LOW_PAD{1'b0}}
  };
  assign out_anchor      = r5_is_int8 ? {ANCHOR_W{1'b0}}      : r5_msb_exp_raw;
  assign out_compare_exp = r5_is_int8 ? {ANCHOR_W{1'b0}}      : r5_norm_exp_raw;
  assign out_special     = r5_is_int8 ? {`DP_SPECIAL_W{1'b0}} : r5_special_raw;

endmodule
