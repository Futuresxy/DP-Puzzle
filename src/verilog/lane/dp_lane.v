`include "dp_defs.vh"

// Multi-precision lane (T1/H2/Q4/E8): S1 unpack, S2 compact products/exponents & 4-way MAX,
// S3 specialized THQ/HQ/Q alignment + fused FP4 bypass + shared Float/INT8 complementer,
// and S4 4-leaf sum tree with unified 2-bit coordinate shift.
// Synchronous active-low reset clears valid bits only; disabled payload registers hold.
//
// S3 shift magnitude -> TC tree leaf (P = LOCAL_W - 2, default 25):
// Precision                    | Shift S | Leaf S | I  | F
// ---------------------------- | ------- | ------ | -- | ----
// TF32 / FP16 / BF16 / MXFP8/6 | 0       | 1      | 2  | P
// MXFP4 / NVFP4 pair (bypass)  | N/A     | 1      | 9  | P-7
// HiF4 pair (bypass)           | N/A     | 1      | 7  | P-5
// INT8 (bypass)                | N/A     | 1      | 15 | P-13
//
// S4 lane SOP (TC):
// Precision       | S | I  | F
// --------------- | - | -- | ----
// TF32            | 1 | 2  | P+2
// FP16 / BF16     | 1 | 3  | P+1
// MXFP8 / MXFP6   | 1 | 4  | P
// MXFP4 / NVFP4   | 1 | 9  | P-5
// HiF4 (e2 fused) | 1 | 9  | P-5
// INT8            | 1 | 17 | P-13
module dp_lane #(
  parameter integer LOCAL_W    = `DP_DEFAULT_LOCAL_W,          // S3 unsigned alignment window width
  parameter integer LEAF_W     = LOCAL_W + 1,                  // S3 two's-complement leaf width
  parameter integer LANE_SOP_W = LEAF_W + $clog2(`DP_Q_LANES)  // S4 4-input tree sum width
) (
  // Control and format configuration
  input  wire                          clock,
  input  wire                          rst_n,
  input  wire                          in_valid,
  input  wire [`DP_TYPE_W-1:0]         in_datatype,

  // Raw A/B lane operands and HiF4 shared exponents
  input  wire [`DP_LANE_W-1:0]         in_a,
  input  wire [`DP_LANE_W-1:0]         in_b,
  input  wire [1:0]                    in_e1_a,
  input  wire [1:0]                    in_e1_b,
  input  wire                          in_e2_a,
  input  wire                          in_e2_b,

  // Stage 2 combinational group exponent MAX interface
  output wire [`DP_PRODUCT_EXP_W-1:0]  out_candidate,
  output wire                          out_candidate_active,
  input  wire [`DP_PRODUCT_EXP_W-1:0]  in_group_max,

  // Stage 4 lane SOP and sideband outputs
  output wire                          out_valid,
  output wire signed [LANE_SOP_W-1:0]  out_sop,
  output wire [`DP_SPECIAL_W-1:0]      out_special,
  output wire                          out_all_negative
);

  localparam integer E_PRODUCT_W  = 2 * `DP_MUL_LO;
  localparam integer E_LEAF_W     = `DP_E_PAIR_W + `DP_E_GUARD;
  localparam integer E_LEAF_PAD   = LEAF_W - E_LEAF_W;
  localparam integer INT_LEAF_PAD = LEAF_W - `DP_INT_PRODUCT_W;
  localparam integer MID_LEAF_W   = E_LEAF_PAD - INT_LEAF_PAD;
  localparam integer SOP_HI_W     = LANE_SOP_W - E_LEAF_PAD;

  // Stage valid and datatype pipeline tracking (r1..r4)
  wire                  r1_valid;
  wire                  r2_valid;
  wire                  r3_valid;
  wire                  r4_valid;
  wire [`DP_TYPE_W-1:0] r1_datatype;
  wire [`DP_TYPE_W-1:0] r2_datatype;
  wire [`DP_TYPE_W-1:0] r3_datatype;

  // Per-stage format family predicates for precision gating and read-side zero restoration
  wire r1_is_tf32;
  wire r1_is_fp16;
  wire r1_is_bf16;
  wire r1_is_th;
  wire r1_is_q;
  wire r1_is_e;
  wire r1_is_hif4;
  wire r1_is_int8;
  wire r1_has_special;

  wire r2_is_tf32;
  wire r2_is_fp16;
  wire r2_is_bf16;
  wire r2_is_th;
  wire r2_is_q;
  wire r2_is_e;
  wire r2_is_hif4;
  wire r2_is_int8;
  wire r2_has_special;

  wire r3_is_tf32;
  wire r3_is_fp16;
  wire r3_is_bf16;
  wire r3_is_th;
  wire r3_is_e2m1;
  wire r3_is_hif4;
  wire r3_is_e;
  wire r3_is_int8;
  wire r3_has_special;

  assign r1_is_tf32     = (r1_datatype == `DP_DT_TF32);
  assign r1_is_fp16     = (r1_datatype == `DP_DT_FP16);
  assign r1_is_bf16     = (r1_datatype == `DP_DT_BF16);
  assign r1_is_th       = r1_is_tf32 | r1_is_fp16 | r1_is_bf16;
  assign r1_is_q        = (r1_datatype == `DP_DT_MX8_E4M3) | (r1_datatype == `DP_DT_MX8_E5M2) |
                          (r1_datatype == `DP_DT_MX6_E3M2) | (r1_datatype == `DP_DT_MX6_E2M3);
  assign r1_is_e        = (r1_datatype == `DP_DT_MXFP4) | (r1_datatype == `DP_DT_NVFP4) | (r1_datatype == `DP_DT_HIF4);
  assign r1_is_hif4     = (r1_datatype == `DP_DT_HIF4);
  assign r1_is_int8     = (r1_datatype == `DP_DT_INT8);
  assign r1_has_special = r1_is_th | (r1_datatype == `DP_DT_MX8_E4M3) | (r1_datatype == `DP_DT_MX8_E5M2);

  assign r2_is_tf32     = (r2_datatype == `DP_DT_TF32);
  assign r2_is_fp16     = (r2_datatype == `DP_DT_FP16);
  assign r2_is_bf16     = (r2_datatype == `DP_DT_BF16);
  assign r2_is_th       = r2_is_tf32 | r2_is_fp16 | r2_is_bf16;
  assign r2_is_q        = (r2_datatype == `DP_DT_MX8_E4M3) | (r2_datatype == `DP_DT_MX8_E5M2) |
                          (r2_datatype == `DP_DT_MX6_E3M2) | (r2_datatype == `DP_DT_MX6_E2M3);
  assign r2_is_e        = (r2_datatype == `DP_DT_MXFP4) | (r2_datatype == `DP_DT_NVFP4) | (r2_datatype == `DP_DT_HIF4);
  assign r2_is_hif4     = (r2_datatype == `DP_DT_HIF4);
  assign r2_is_int8     = (r2_datatype == `DP_DT_INT8);
  assign r2_has_special = r2_is_th | (r2_datatype == `DP_DT_MX8_E4M3) | (r2_datatype == `DP_DT_MX8_E5M2);

  assign r3_is_tf32     = (r3_datatype == `DP_DT_TF32);
  assign r3_is_fp16     = (r3_datatype == `DP_DT_FP16);
  assign r3_is_bf16     = (r3_datatype == `DP_DT_BF16);
  assign r3_is_th       = r3_is_tf32 | r3_is_fp16 | r3_is_bf16;
  assign r3_is_e2m1     = (r3_datatype == `DP_DT_MXFP4) | (r3_datatype == `DP_DT_NVFP4);
  assign r3_is_hif4     = (r3_datatype == `DP_DT_HIF4);
  assign r3_is_e        = r3_is_e2m1 | r3_is_hif4;
  assign r3_is_int8     = (r3_datatype == `DP_DT_INT8);
  assign r3_has_special = r3_is_th | (r3_datatype == `DP_DT_MX8_E4M3) | (r3_datatype == `DP_DT_MX8_E5M2);

  // ==== Stage 1: Compact Unpack and Pre-Paired Special/Sign Capture ====
  wire [`DP_UNPACK_MANT_W-1:0] unpack_mantissa_mul_a_mantissas;
  wire [`DP_UNPACK_MANT_W-1:0] unpack_mantissa_mul_b_mantissas;
  wire [`DP_UNPACK_EXP_W-1:0]  unpack_exponent_add_a_exponents;
  wire [`DP_UNPACK_EXP_W-1:0]  unpack_exponent_add_b_exponents;
  wire [`DP_E_LANES-1:0]       r1_product_negative;
  wire [`DP_Q_LANES-1:0]       r1_product_active;
  wire [`DP_SPECIAL_W-1:0]     r1_special_flags;
  wire                         r1_all_products_negative;

  dp_lane_unpack #(
    .QE_ONLY          (0),
    .PRECISION_GATING (1)
  ) u_lane_unpack (
    .clock                (clock),
    .rst_n                (rst_n),
    .in_valid             (in_valid),
    .in_s0_datatype       (in_datatype),
    .in_s1_datatype       (r1_datatype),
    .in_a                 (in_a),
    .in_b                 (in_b),
    .in_e1_a              (in_e1_a),
    .in_e1_b              (in_e1_b),
    .in_e2_a              (in_e2_a),
    .in_e2_b              (in_e2_b),
    .out_a_mantissas      (unpack_mantissa_mul_a_mantissas),
    .out_b_mantissas      (unpack_mantissa_mul_b_mantissas),
    .out_a_exponents      (unpack_exponent_add_a_exponents),
    .out_b_exponents      (unpack_exponent_add_b_exponents),
    .out_product_negative (r1_product_negative),
    .out_product_active   (r1_product_active),
    .out_special          (r1_special_flags),
    .out_all_negative     (r1_all_products_negative)
  );

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s0_s1_valid (.clock(clock), .rst_n(rst_n), .in_d(in_valid), .out_q(r1_valid));
  dp_lib_DFFE #(.WIDTH(`DP_TYPE_W))
  ff_s0_s1_type_s1 (.clock(clock), .in_en(rst_n & in_valid), .in_d(in_datatype), .out_q(r1_datatype));

  // ==== Stage 2: Compact Mantissa Multiply, T/H/Q Exponent Add, and 4-Way MAX ====
  wire [`DP_PRODUCT_EXP_W-1:0]                  e0_d;
  wire [`DP_PRODUCT_EXP_W-1:0]                  e1_d;
  wire [`DP_Q_EXP_W:0]                          e2_d;
  wire [`DP_Q_EXP_W:0]                          e3_d;
  wire [`DP_E_GUARD-1:0]                        hif4_e2_sum_d;
  wire [`DP_Q_LANES*(`DP_PRODUCT_EXP_W+1)-1:0]  exponent_max_candidates;
  wire [`DP_Q_LANES-1:0]                        exponent_max_active;
  wire signed [`DP_PRODUCT_EXP_W:0]             lane_max_exponent;

  wire [`DP_PRODUCT_W-1:0]                      p0_d;
  wire [`DP_PRODUCT_W-1:0]                      p1_d;
  wire [`DP_INT_PRODUCT_W-2:0]                  p2_d;
  wire [`DP_INT_PRODUCT_W-2:0]                  p3_d;
  wire [4*E_PRODUCT_W-1:0]                      p_e_hi_d;

  dp_exponent_bank u_exponent_add (
    .in_datatype    (r1_datatype),
    .in_enable      (r1_valid),
    .in_a_exponents (unpack_exponent_add_a_exponents),
    .in_b_exponents (unpack_exponent_add_b_exponents),
    .out_e0         (e0_d),
    .out_e1         (e1_d),
    .out_e2         (e2_d),
    .out_e3         (e3_d)
  );

  // 2-gate half-adder for HiF4 shared e2 sum (bypassed out of 8-bit exponent adders)
  assign hif4_e2_sum_d = {
    unpack_exponent_add_a_exponents[0] & unpack_exponent_add_b_exponents[0],
    unpack_exponent_add_a_exponents[0] ^ unpack_exponent_add_b_exponents[0]
  };

  // 4-way lane exponent MAX (T/H/Q only; E and INT8 bypass exponent alignment)
  assign exponent_max_candidates = {
    {4'd0, e3_d},
    {4'd0, e2_d},
    {1'b0, e1_d},
    {1'b0, e0_d}
  };
  assign exponent_max_active = (r1_is_e | r1_is_int8) ? {`DP_Q_LANES{1'b0}} : r1_product_active;

  dp_max_tree #(
    .N (`DP_Q_LANES),
    .W (`DP_PRODUCT_EXP_W + 1)
  ) u_lane_exponent_max (
    .in_values  (exponent_max_candidates),
    .in_active  (exponent_max_active),
    .out_max    (lane_max_exponent),
    .out_active (out_candidate_active)
  );

  assign out_candidate = lane_max_exponent[`DP_PRODUCT_EXP_W-1:0];

  dp_mantissa_bank u_mantissa_mul_bank (
    .in_datatype    (r1_datatype),
    .in_enable      (r1_valid),
    .in_a_mantissas (unpack_mantissa_mul_a_mantissas),
    .in_b_mantissas (unpack_mantissa_mul_b_mantissas),
    .out_p0         (p0_d),
    .out_p1         (p1_d),
    .out_p2         (p2_d),
    .out_p3         (p3_d),
    .out_e_hi       (p_e_hi_d)
  );

  // Stage 2 compact, precision-gated register boundary (108b products + 30b exp + 2b HiF4 + 30b sideband)
  wire r1_en;
  assign r1_en = rst_n & r1_valid;

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s1_s2_valid (.clock(clock), .rst_n(rst_n), .in_d(r1_valid), .out_q(r2_valid));

  // Product registers (106 FFs total: 2x22b + 2x15b + 4x8b)
  wire [7:0]               r2_p0_lo8;
  wire [7:0]               r2_p0_mid8;
  wire [5:0]               r2_p0_hi6;
  wire [7:0]               r2_p1_lo8;
  wire [7:0]               r2_p1_mid8;
  wire [5:0]               r2_p1_hi6;
  wire [7:0]               r2_p2_lo8;
  wire [7:0]               r2_p3_lo8;
  wire [6:0]               r2_p2_hi7;
  wire [6:0]               r2_p3_hi7;
  wire [4*E_PRODUCT_W-1:0] r2_e_hi_raw;

  dp_lib_DFFE #(.WIDTH(8))
  ff_s1_s2_p0_lo8 (.clock(clock), .in_en(r1_en), .in_d(p0_d[7:0]), .out_q(r2_p0_lo8));
  dp_lib_DFFE #(.WIDTH(8))
  ff_s1_s2_p0_mid8 (.clock(clock), .in_en(r1_en & ~r1_is_q & ~r1_is_e), .in_d(p0_d[15:8]), .out_q(r2_p0_mid8));
  dp_lib_DFFE #(.WIDTH(6))
  ff_s1_s2_p0_hi6 (.clock(clock), .in_en(r1_en & (r1_is_tf32 | r1_is_fp16)), .in_d(p0_d[21:16]), .out_q(r2_p0_hi6));

  dp_lib_DFFE #(.WIDTH(8))
  ff_s1_s2_p1_lo8 (.clock(clock), .in_en(r1_en & ~r1_is_tf32), .in_d(p1_d[7:0]), .out_q(r2_p1_lo8));
  dp_lib_DFFE #(.WIDTH(8))
  ff_s1_s2_p1_mid8 (.clock(clock), .in_en(r1_en & (r1_is_fp16 | r1_is_bf16 | r1_is_int8)), .in_d(p1_d[15:8]), .out_q(r2_p1_mid8));
  dp_lib_DFFE #(.WIDTH(6))
  ff_s1_s2_p1_hi6 (.clock(clock), .in_en(r1_en & r1_is_fp16), .in_d(p1_d[21:16]), .out_q(r2_p1_hi6));

  dp_lib_DFFE #(.WIDTH(16))
  ff_s1_s2_p23_lo8 (.clock(clock), .in_en(r1_en & ~r1_is_th), .in_d({p3_d[7:0], p2_d[7:0]}), .out_q({r2_p3_lo8, r2_p2_lo8}));
  dp_lib_DFFE #(.WIDTH(14))
  ff_s1_s2_p23_hi7 (.clock(clock), .in_en(r1_en & r1_is_int8), .in_d({p3_d[14:8], p2_d[14:8]}), .out_q({r2_p3_hi7, r2_p2_hi7}));

  dp_lib_DFFE #(.WIDTH(4 * E_PRODUCT_W))
  ff_s1_s2_e_hi (.clock(clock), .in_en(r1_en & r1_is_e), .in_d(p_e_hi_d), .out_q(r2_e_hi_raw));

  wire [`DP_PRODUCT_W-1:0]     r2_p0;
  wire [`DP_PRODUCT_W-1:0]     r2_p1;
  wire [`DP_INT_PRODUCT_W-2:0] r2_p2;
  wire [`DP_INT_PRODUCT_W-2:0] r2_p3;
  wire [4*E_PRODUCT_W-1:0]     r2_e_hi;

  assign r2_p0   = {
    (r2_is_tf32 | r2_is_fp16) ? r2_p0_hi6  : 6'd0,
    (~r2_is_q & ~r2_is_e)     ? r2_p0_mid8 : 8'd0,
    r2_p0_lo8
  };
  assign r2_p1   = {
    r2_is_fp16                               ? r2_p1_hi6  : 6'd0,
    (r2_is_fp16 | r2_is_bf16 | r2_is_int8)   ? r2_p1_mid8 : 8'd0,
    ~r2_is_tf32                              ? r2_p1_lo8  : 8'd0
  };
  assign r2_p2   = {(r2_is_int8 ? r2_p2_hi7 : 7'd0), (~r2_is_th ? r2_p2_lo8 : 8'd0)};
  assign r2_p3   = {(r2_is_int8 ? r2_p3_hi7 : 7'd0), (~r2_is_th ? r2_p3_lo8 : 8'd0)};
  assign r2_e_hi = r2_is_e ? r2_e_hi_raw : {(4 * E_PRODUCT_W){1'b0}};

  // Exponent registers (30 FFs + 2b HiF4)
  wire [`DP_Q_EXP_W:0]                     r2_e0_lo6;
  wire [`DP_PRODUCT_EXP_W-`DP_Q_EXP_W-2:0] r2_e0_hi3;
  wire [`DP_Q_EXP_W:0]                     r2_e1_lo6;
  wire [`DP_PRODUCT_EXP_W-`DP_Q_EXP_W-2:0] r2_e1_hi3;
  wire [`DP_Q_EXP_W:0]                     r2_e2_raw;
  wire [`DP_Q_EXP_W:0]                     r2_e3_raw;
  wire [`DP_E_GUARD-1:0]                   r2_hif4_exponent;

  dp_lib_DFFE #(.WIDTH(`DP_Q_EXP_W + 1))
  ff_s1_s2_e0_lo6 (.clock(clock), .in_en(r1_en & ~r1_is_e & ~r1_is_int8), .in_d(e0_d[`DP_Q_EXP_W:0]), .out_q(r2_e0_lo6));
  dp_lib_DFFE #(.WIDTH(`DP_PRODUCT_EXP_W - `DP_Q_EXP_W - 1))
  ff_s1_s2_e0_hi3 (.clock(clock), .in_en(r1_en & (r1_is_tf32 | r1_is_bf16)), .in_d(e0_d[`DP_PRODUCT_EXP_W-1:`DP_Q_EXP_W+1]), .out_q(r2_e0_hi3));

  dp_lib_DFFE #(.WIDTH(`DP_Q_EXP_W + 1))
  ff_s1_s2_e1_lo6 (.clock(clock), .in_en(r1_en & ~r1_is_tf32 & ~r1_is_e & ~r1_is_int8), .in_d(e1_d[`DP_Q_EXP_W:0]), .out_q(r2_e1_lo6));
  dp_lib_DFFE #(.WIDTH(`DP_PRODUCT_EXP_W - `DP_Q_EXP_W - 1))
  ff_s1_s2_e1_hi3 (.clock(clock), .in_en(r1_en & r1_is_bf16), .in_d(e1_d[`DP_PRODUCT_EXP_W-1:`DP_Q_EXP_W+1]), .out_q(r2_e1_hi3));

  dp_lib_DFFE #(.WIDTH(2 * (`DP_Q_EXP_W + 1)))
  ff_s1_s2_e23_q (.clock(clock), .in_en(r1_en & r1_is_q), .in_d({e3_d, e2_d}), .out_q({r2_e3_raw, r2_e2_raw}));
  dp_lib_DFFE #(.WIDTH(`DP_E_GUARD))
  ff_s1_s2_hif4_e2 (.clock(clock), .in_en(r1_en & r1_is_hif4), .in_d(hif4_e2_sum_d), .out_q(r2_hif4_exponent));

  wire [`DP_PRODUCT_EXP_W-1:0] r2_e0;
  wire [`DP_PRODUCT_EXP_W-1:0] r2_e1;
  wire [`DP_Q_EXP_W:0]         r2_e2;
  wire [`DP_Q_EXP_W:0]         r2_e3;

  assign r2_e0 = (~r2_is_e & ~r2_is_int8) ?
                 {((r2_is_tf32 | r2_is_bf16) ? r2_e0_hi3 : 3'd0), r2_e0_lo6} :
                 {`DP_PRODUCT_EXP_W{1'b0}};
  assign r2_e1 = (~r2_is_tf32 & ~r2_is_e & ~r2_is_int8) ?
                 {(r2_is_bf16 ? r2_e1_hi3 : 3'd0), r2_e1_lo6} :
                 {`DP_PRODUCT_EXP_W{1'b0}};
  assign r2_e2 = r2_is_q ? r2_e2_raw : {(`DP_Q_EXP_W + 1){1'b0}};
  assign r2_e3 = r2_is_q ? r2_e3_raw : {(`DP_Q_EXP_W + 1){1'b0}};

  // Bundled and precision-gated S2 sideband registers (30 FFs; drops dead active[7:4])
  wire [`DP_Q_LANES-1:0]       r2_neg_lo;
  wire [`DP_Q_LANES-1:0]       r2_neg_hi_raw;
  wire [`DP_E_LANES-1:0]       r2_product_negative;
  wire [`DP_Q_LANES-1:0]       r2_product_active;
  wire [`DP_PRODUCT_EXP_W-1:0] r2_group_anchor_raw;
  wire [`DP_PRODUCT_EXP_W-1:0] r2_group_anchor;
  wire [`DP_SPECIAL_W-1:0]     r2_special_raw;
  wire [`DP_SPECIAL_W-1:0]     r2_special_flags;
  wire                         r2_all_products_negative;

  dp_lib_DFFE #(.WIDTH(`DP_TYPE_W + 1 + 2 * `DP_Q_LANES))
  ff_s1_s2_ctrl_lo (.clock(clock), .in_en(r1_en), .in_d({r1_datatype, r1_all_products_negative, r1_product_negative[3:0], r1_product_active}), .out_q({r2_datatype, r2_all_products_negative, r2_neg_lo, r2_product_active}));
  dp_lib_DFFE #(.WIDTH(`DP_Q_LANES))
  ff_s1_s2_e_neg_hi (.clock(clock), .in_en(r1_en & r1_is_e), .in_d(r1_product_negative[7:4]), .out_q(r2_neg_hi_raw));
  dp_lib_DFFE #(.WIDTH(`DP_PRODUCT_EXP_W))
  ff_s1_s2_anchor (.clock(clock), .in_en(r1_en & ~r1_is_e & ~r1_is_int8), .in_d(in_group_max), .out_q(r2_group_anchor_raw));
  dp_lib_DFFE #(.WIDTH(`DP_SPECIAL_W))
  ff_s1_s2_special (.clock(clock), .in_en(r1_en & r1_has_special), .in_d(r1_special_flags), .out_q(r2_special_raw));

  assign r2_product_negative = {(r2_is_e ? r2_neg_hi_raw : {`DP_Q_LANES{1'b0}}), r2_neg_lo};
  assign r2_group_anchor     = (~r2_is_e & ~r2_is_int8) ? r2_group_anchor_raw : {`DP_PRODUCT_EXP_W{1'b0}};
  assign r2_special_flags    = r2_has_special ? r2_special_raw : {`DP_SPECIAL_W{1'b0}};

  // ==== Stage 3: Specialized Local Alignment, Fused FP4 Pair Sum, and Ones-Complement ====
  wire [`DP_Q_LANES*LEAF_W-1:0] aligned_leaves_d;
  wire [2:0]                    cin_sum_d;
  wire [`DP_Q_LANES*LEAF_W-1:0] r3_aligned_leaves;
  wire [2:0]                    r3_cin_sum_raw;
  wire [2:0]                    r3_cin_sum;
  wire [`DP_E_GUARD-1:0]        r3_hif4_exponent;
  wire [`DP_SPECIAL_W-1:0]      r3_special_raw;
  wire [`DP_SPECIAL_W-1:0]      r3_special_flags;
  wire                          r3_all_products_negative;

  dp_lane_align #(
    .LOCAL_W (LOCAL_W),
    .LEAF_W  (LEAF_W),
    .QE_ONLY (0)
  ) u_local_alignment (
    .in_valid    (r2_valid),
    .in_datatype (r2_datatype),
    .in_p0       (r2_p0),
    .in_p1       (r2_p1),
    .in_p2       (r2_p2),
    .in_p3       (r2_p3),
    .in_e_hi     (r2_e_hi),
    .in_negative (r2_product_negative),
    .in_active   (r2_product_active),
    .in_anchor   (r2_group_anchor),
    .in_e0       (r2_e0),
    .in_e1       (r2_e1),
    .in_e2       (r2_e2),
    .in_e3       (r2_e3),
    .out_leaves  (aligned_leaves_d),
    .out_cin_sum (cin_sum_d)
  );

  // Stage 3 register boundary (per-leaf active gating + 3-segment E/INT8 zero-padding gating)
  wire r2_en;
  assign r2_en = rst_n & r2_valid;

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s2_s3_valid (.clock(clock), .rst_n(rst_n), .in_d(r2_valid), .out_q(r3_valid));
  dp_lib_DFFE #(.WIDTH(`DP_E_GUARD))
  ff_s2_s3_hif4_e2 (.clock(clock), .in_en(r2_en & r2_is_hif4), .in_d(r2_hif4_exponent), .out_q(r3_hif4_exponent));
  dp_lib_DFFE #(.WIDTH(3))
  ff_s2_s3_cin_sum (.clock(clock), .in_en(r2_en & ~r2_is_e), .in_d(cin_sum_d), .out_q(r3_cin_sum_raw));

  assign r3_cin_sum = r3_is_e ? 3'd0 : r3_cin_sum_raw;

  genvar leaf_index;
  generate
    for (leaf_index = 0; leaf_index < `DP_Q_LANES; leaf_index = leaf_index + 1) begin : g_leaf_register
      wire                    s2_leaf_active;
      wire                    s3_leaf_active;
      wire [E_LEAF_W-1:0]     r3_leaf_hi;
      wire [MID_LEAF_W-1:0]   r3_leaf_mid;
      wire [INT_LEAF_PAD-1:0] r3_leaf_lo;

      assign s2_leaf_active = (leaf_index == 0) ? 1'b1 :
                              (leaf_index == 1) ? ~r2_is_tf32 :
                                                  ~r2_is_th;
      assign s3_leaf_active = (leaf_index == 0) ? 1'b1 :
                              (leaf_index == 1) ? ~r3_is_tf32 :
                                                  ~r3_is_th;

      dp_lib_DFFE #(.WIDTH(E_LEAF_W))
      ff_s2_s3_leaf_hi (.clock(clock), .in_en(r2_en & s2_leaf_active), .in_d(aligned_leaves_d[leaf_index*LEAF_W+E_LEAF_PAD+:E_LEAF_W]), .out_q(r3_leaf_hi));
      dp_lib_DFFE #(.WIDTH(MID_LEAF_W))
      ff_s2_s3_leaf_mid (.clock(clock), .in_en(r2_en & s2_leaf_active & ~r2_is_e), .in_d(aligned_leaves_d[leaf_index*LEAF_W+INT_LEAF_PAD+:MID_LEAF_W]), .out_q(r3_leaf_mid));
      dp_lib_DFFE #(.WIDTH(INT_LEAF_PAD))
      ff_s2_s3_leaf_lo (.clock(clock), .in_en(r2_en & s2_leaf_active & ~r2_is_e & ~r2_is_int8), .in_d(aligned_leaves_d[leaf_index*LEAF_W+:INT_LEAF_PAD]), .out_q(r3_leaf_lo));

      assign r3_aligned_leaves[leaf_index*LEAF_W+:LEAF_W] = {
        s3_leaf_active                            ? r3_leaf_hi  : {E_LEAF_W{1'b0}},
        (s3_leaf_active & ~r3_is_e)               ? r3_leaf_mid : {MID_LEAF_W{1'b0}},
        (s3_leaf_active & ~r3_is_e & ~r3_is_int8) ? r3_leaf_lo  : {INT_LEAF_PAD{1'b0}}
      };
    end
  endgenerate

  dp_lib_DFFE #(.WIDTH(`DP_TYPE_W + 1))
  ff_s2_s3_ctrl (.clock(clock), .in_en(r2_en), .in_d({r2_datatype, r2_all_products_negative}), .out_q({r3_datatype, r3_all_products_negative}));
  dp_lib_DFFE #(.WIDTH(`DP_SPECIAL_W))
  ff_s2_s3_special (.clock(clock), .in_en(r2_en & r2_has_special), .in_d(r2_special_flags), .out_q(r3_special_raw));

  assign r3_special_flags = r3_has_special ? r3_special_raw : {`DP_SPECIAL_W{1'b0}};

  // ==== Stage 4: Flat 4:2 + 3:2 CSA Compression, Unique 30b CPA, and 2-Bit Shift Normalization ====
  wire [LANE_SOP_W-1:0]        leaf0_ext;
  wire [LANE_SOP_W-1:0]        leaf1_ext;
  wire [LANE_SOP_W-1:0]        leaf2_ext;
  wire [LANE_SOP_W-1:0]        leaf3_ext;
  wire [LANE_SOP_W-1:0]        cin_term;
  wire [LANE_SOP_W-1:0]        csa42_sum;
  wire [LANE_SOP_W-1:0]        csa42_carry;
  wire [LANE_SOP_W-1:0]        csa32_sum;
  wire [LANE_SOP_W-1:0]        csa32_carry;
  wire signed [LANE_SOP_W-1:0] lane_sum_d;
  wire [1:0]                   s3_lane_shift;
  wire [LANE_SOP_W-1:0]        lane_sop_d;

  assign leaf0_ext = {{2{r3_aligned_leaves[0*LEAF_W+LEAF_W-1]}}, r3_aligned_leaves[0*LEAF_W+:LEAF_W]};
  assign leaf1_ext = {{2{r3_aligned_leaves[1*LEAF_W+LEAF_W-1]}}, r3_aligned_leaves[1*LEAF_W+:LEAF_W]};
  assign leaf2_ext = {{2{r3_aligned_leaves[2*LEAF_W+LEAF_W-1]}}, r3_aligned_leaves[2*LEAF_W+:LEAF_W]};
  assign leaf3_ext = {{2{r3_aligned_leaves[3*LEAF_W+LEAF_W-1]}}, r3_aligned_leaves[3*LEAF_W+:LEAF_W]};
  assign cin_term  = r3_is_int8 ?
                     {{(LANE_SOP_W - INT_LEAF_PAD - 3){1'b0}}, r3_cin_sum, {INT_LEAF_PAD{1'b0}}} :
                     {{(LANE_SOP_W - 3){1'b0}}, r3_cin_sum};

  dp_csa_4to2 #(.W(LANE_SOP_W)) u_leaf_csa42 (
    .in_a      (leaf0_ext),
    .in_b      (leaf1_ext),
    .in_c      (leaf2_ext),
    .in_d      (leaf3_ext),
    .out_sum   (csa42_sum),
    .out_carry (csa42_carry)
  );

  dp_csa_3to2 #(.W(LANE_SOP_W)) u_cin_csa32 (
    .in_a      (csa42_sum),
    .in_b      (csa42_carry),
    .in_c      (cin_term),
    .out_sum   (csa32_sum),
    .out_carry (csa32_carry)
  );

  assign lane_sum_d = $signed(csa32_sum + csa32_carry);

  // Unified left shift (0/1/2 bits): TF32 & MX/NV = 2, FP16/BF16 = 1, HiF4 = e2_sum (0..2), Q/INT8 = 0
  assign s3_lane_shift = r3_is_hif4               ? r3_hif4_exponent :
                         (r3_is_tf32 | r3_is_e2m1) ? 2'd2 :
                         (r3_is_fp16 | r3_is_bf16) ? 2'd1 :
                                                     2'd0;
  assign lane_sop_d    = (s3_lane_shift == 2'd2) ? {lane_sum_d[LANE_SOP_W-3:0], 2'b00} :
                         (s3_lane_shift == 2'd1) ? {lane_sum_d[LANE_SOP_W-2:0], 1'b0} :
                                                   lane_sum_d;

  // Stage 4 register boundary (gates structural trailing zeros on E [15:0] and INT8 [11:0])
  wire                    r3_en;
  wire [SOP_HI_W-1:0]     r4_sop_hi;
  wire [MID_LEAF_W-1:0]   r4_sop_mid;
  wire [INT_LEAF_PAD-1:0] r4_sop_lo;
  wire                    r4_is_e;
  wire                    r4_is_int8;
  wire                    r4_has_special;
  wire [`DP_SPECIAL_W-1:0] r4_special_raw;

  assign r3_en = rst_n & r3_valid;

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s3_s4_valid (.clock(clock), .rst_n(rst_n), .in_d(r3_valid), .out_q(r4_valid));
  dp_lib_DFFE #(.WIDTH(SOP_HI_W))
  ff_s3_s4_sop_hi (.clock(clock), .in_en(r3_en), .in_d(lane_sop_d[LANE_SOP_W-1:E_LEAF_PAD]), .out_q(r4_sop_hi));
  dp_lib_DFFE #(.WIDTH(MID_LEAF_W))
  ff_s3_s4_sop_mid (.clock(clock), .in_en(r3_en & ~r3_is_e), .in_d(lane_sop_d[E_LEAF_PAD-1:INT_LEAF_PAD]), .out_q(r4_sop_mid));
  dp_lib_DFFE #(.WIDTH(INT_LEAF_PAD))
  ff_s3_s4_sop_lo (.clock(clock), .in_en(r3_en & ~r3_is_e & ~r3_is_int8), .in_d(lane_sop_d[INT_LEAF_PAD-1:0]), .out_q(r4_sop_lo));
  dp_lib_DFFE #(.WIDTH(4))
  ff_s3_s4_ctrl (.clock(clock), .in_en(r3_en), .in_d({r3_is_e, r3_is_int8, r3_has_special, r3_all_products_negative}), .out_q({r4_is_e, r4_is_int8, r4_has_special, out_all_negative}));
  dp_lib_DFFE #(.WIDTH(`DP_SPECIAL_W))
  ff_s3_s4_special (.clock(clock), .in_en(r3_en & r3_has_special), .in_d(r3_special_flags), .out_q(r4_special_raw));

  assign out_valid   = r4_valid;
  assign out_sop     = $signed({
    r4_sop_hi,
    (~r4_is_e)               ? r4_sop_mid : {MID_LEAF_W{1'b0}},
    (~r4_is_e & ~r4_is_int8) ? r4_sop_lo  : {INT_LEAF_PAD{1'b0}}
  });
  assign out_special = r4_has_special ? r4_special_raw : {`DP_SPECIAL_W{1'b0}};

endmodule
