`include "dp_defs.vh"

// QE mixed lane (Q4/E8, v2.0 microarchitecture):
// S1 unified QE unpack, S2 8x(4x4) products + 4 Q exponent adders + 4-way Q MAX + 2-gate HiF4 e2,
// S3 specialized Q align / E fused pair sum + XOR ones' complement, and S4 flat 4:2+3:2 CSA +
// unique 30-bit CPA + 3-way constant-splice E coordinate shift with full Q/E precision gating.
//
// S3 shift magnitude -> leaf (P = LOCAL_W - 2, default 25):
// Precision       | Shift S | Leaf S | I | F
// --------------- | ------- | ------ | - | ---
// MXFP8 / MXFP6   | 0       | 1      | 2 | P
// MXFP4 / NVFP4   | N/A     | 1      | 9 | P-7
// HiF4            | N/A     | 1      | 7 | P-5
//
// S4 lane SOP (TC):
// Precision / signal | S | I | F
// ------------------ | - | - | ---
// MXFP8 / MXFP6      | 1 | 4 | P
// MXFP4 / NVFP4/HiF4 | 1 | 9 | P-5
module dp_lane_qe #(
  parameter integer LOCAL_W    = `DP_DEFAULT_LOCAL_W,          // S3 unsigned alignment window width
  parameter integer LEAF_W     = LOCAL_W + 1,                  // S3 signed leaf width
  parameter integer LANE_SOP_W = LEAF_W + $clog2(`DP_Q_LANES)  // S4 4-input tree sum width
) (
  // Control and format configuration
  input  wire                          clock,
  input  wire                          rst_n,
  input  wire                          in_valid,
  input  wire [        `DP_TYPE_W-1:0] in_datatype,

  // Raw A/B lane operands and HiF4 shared exponents
  input  wire [        `DP_LANE_W-1:0] in_a,
  input  wire [        `DP_LANE_W-1:0] in_b,
  input  wire [                   1:0] in_e1_a,
  input  wire [                   1:0] in_e1_b,
  input  wire                          in_e2_a,
  input  wire                          in_e2_b,

  // Stage 2 combinational group exponent MAX interface (Q formats only)
  output wire [     (`DP_Q_EXP_W+1)-1:0] out_candidate,
  output wire                            out_candidate_active,
  input  wire [     (`DP_Q_EXP_W+1)-1:0] in_group_max,

  // Stage 4 lane SOP and sideband outputs
  output wire                            out_valid,
  output wire signed [   LANE_SOP_W-1:0] out_sop,
  output wire [       `DP_SPECIAL_W-1:0] out_special,
  output wire                            out_all_negative
);

  localparam integer QE_PROD_W  = 2 * `DP_EIGHTH_W;          // 8 bits
  localparam integer QE_EXP_W   = `DP_Q_EXP_W + 1;           // 6 bits
  localparam integer E_LEAF_W   = `DP_E_PAIR_W + `DP_E_GUARD; // 12 bits
  localparam integer E_LEAF_PAD = LEAF_W - E_LEAF_W;          // 16 bits at LOCAL_W=27
  localparam integer SOP_HI_W   = LANE_SOP_W - E_LEAF_PAD;    // 14 bits at LOCAL_W=27

  // Stage valid and datatype tracking (r1..r4)
  wire                  r1_valid;
  wire                  r2_valid;
  wire                  r3_valid;
  wire                  r4_valid;
  wire [`DP_TYPE_W-1:0] r1_datatype;
  wire [`DP_TYPE_W-1:0] r2_datatype;
  wire [`DP_TYPE_W-1:0] r3_datatype;
  wire                  r1_is_e;
  wire                  r2_is_e;
  wire                  r3_is_e;
  wire                  r1_is_hif4;
  wire                  r2_is_hif4;
  wire                  r3_is_hif4;

  assign r1_is_e    = (r1_datatype == `DP_DT_MXFP4) | (r1_datatype == `DP_DT_NVFP4) | (r1_datatype == `DP_DT_HIF4);
  assign r2_is_e    = (r2_datatype == `DP_DT_MXFP4) | (r2_datatype == `DP_DT_NVFP4) | (r2_datatype == `DP_DT_HIF4);
  assign r3_is_e    = (r3_datatype == `DP_DT_MXFP4) | (r3_datatype == `DP_DT_NVFP4) | (r3_datatype == `DP_DT_HIF4);
  assign r1_is_hif4 = (r1_datatype == `DP_DT_HIF4);
  assign r2_is_hif4 = (r2_datatype == `DP_DT_HIF4);
  assign r3_is_hif4 = (r3_datatype == `DP_DT_HIF4);

  // ==== Stage 1: Unified QE Unpack and Pre-Paired Special/Sign Capture ====
  wire [`DP_UNPACK_MANT_W-1:0] unpack_a_mantissas;
  wire [`DP_UNPACK_MANT_W-1:0] unpack_b_mantissas;
  wire [ `DP_UNPACK_EXP_W-1:0] unpack_a_exponents;
  wire [ `DP_UNPACK_EXP_W-1:0] unpack_b_exponents;
  wire [      `DP_E_LANES-1:0] r1_product_negative;
  wire [      `DP_Q_LANES-1:0] r1_product_active;
  wire [    `DP_SPECIAL_W-1:0] r1_special_flags;
  wire                         r1_all_products_negative;

  dp_lane_unpack #(
    .QE_ONLY          (1),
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
    .out_a_mantissas      (unpack_a_mantissas),
    .out_b_mantissas      (unpack_b_mantissas),
    .out_a_exponents      (unpack_a_exponents),
    .out_b_exponents      (unpack_b_exponents),
    .out_product_negative (r1_product_negative),
    .out_product_active   (r1_product_active),
    .out_special          (r1_special_flags),
    .out_all_negative     (r1_all_products_negative)
  );

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s0_s1_valid (.clock(clock), .rst_n(rst_n), .in_d(in_valid), .out_q(r1_valid));
  dp_lib_DFFE #(.WIDTH(`DP_TYPE_W))
  ff_s0_s1_datatype (.clock(clock), .in_en(rst_n & in_valid), .in_d(in_datatype), .out_q(r1_datatype));

  // ==== Stage 2: 8x(4x4) Product Bank, 4 Q Exponent Adders, and 4-Way Q MAX ====
  wire [`DP_E_LANES*QE_PROD_W-1:0]    products_d;
  wire [`DP_Q_LANES*QE_EXP_W-1:0]     q_exponents_d;
  wire [             `DP_E_GUARD-1:0] hif4_e2_sum_d;
  wire [`DP_Q_LANES*(QE_EXP_W+1)-1:0] q_max_candidates;
  wire [             `DP_Q_LANES-1:0] q_max_active;
  wire signed [           QE_EXP_W:0] lane_max_exponent;

  dp_qe_product_bank u_product_bank (
    .in_datatype     (r1_datatype),
    .in_enable       (r1_valid),
    .in_a_mantissas  (unpack_a_mantissas),
    .in_b_mantissas  (unpack_b_mantissas),
    .in_a_exponents  (unpack_a_exponents),
    .in_b_exponents  (unpack_b_exponents),
    .out_products    (products_d),
    .out_q_exponents (q_exponents_d),
    .out_hif4_e2_sum (hif4_e2_sum_d)
  );

  genvar element_index;
  generate
    for (element_index = 0; element_index < `DP_Q_LANES; element_index = element_index + 1) begin : g_q_candidate
      assign q_max_candidates[element_index*(QE_EXP_W+1)+:QE_EXP_W+1] = {
        1'b0,
        q_exponents_d[element_index*QE_EXP_W+:QE_EXP_W]
      };
    end
  endgenerate

  // E formats bypass cross-lane MAX; 4-way tree saves 57% comparators vs legacy 8-way tree
  assign q_max_active = r1_is_e ? {`DP_Q_LANES{1'b0}} : r1_product_active;

  dp_max_tree #(
    .N (`DP_Q_LANES),
    .W (QE_EXP_W + 1)
  ) u_lane_exponent_max (
    .in_values  (q_max_candidates),
    .in_active  (q_max_active),
    .out_max    (lane_max_exponent),
    .out_active (out_candidate_active)
  );

  assign out_candidate = lane_max_exponent[QE_EXP_W-1:0];

  // Stage 2 precision-gated register banks (Q gates off E hi-slots; E gates off Q exponents/anchor/special)
  wire                             r1_en;
  wire [`DP_Q_LANES*QE_PROD_W-1:0] r2_products_lo;
  wire [`DP_Q_LANES*QE_PROD_W-1:0] r2_products_hi_raw;
  wire [`DP_Q_LANES*QE_PROD_W-1:0] r2_products_hi;
  wire [          `DP_Q_LANES-1:0] r2_neg_lo;
  wire [          `DP_Q_LANES-1:0] r2_neg_hi_raw;
  wire [          `DP_E_LANES-1:0] r2_product_negative;
  wire [ `DP_Q_LANES*QE_EXP_W-1:0] r2_q_exponents_raw;
  wire [ `DP_Q_LANES*QE_EXP_W-1:0] r2_q_exponents;
  wire [          `DP_Q_LANES-1:0] r2_product_active_raw;
  wire [          `DP_Q_LANES-1:0] r2_product_active;
  wire [             QE_EXP_W-1:0] r2_group_anchor_raw;
  wire [             QE_EXP_W-1:0] r2_group_anchor;
  wire [        `DP_SPECIAL_W-1:0] r2_special_raw;
  wire [        `DP_SPECIAL_W-1:0] r2_special_flags;
  wire [          `DP_E_GUARD-1:0] r2_hif4_e2_sum;
  wire                             r2_all_products_negative;

  assign r1_en = rst_n & r1_valid;

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s1_s2_valid (.clock(clock), .rst_n(rst_n), .in_d(r1_valid), .out_q(r2_valid));
  dp_lib_DFFE #(.WIDTH(`DP_Q_LANES * QE_PROD_W + `DP_Q_LANES + `DP_TYPE_W + 1))
  ff_s1_s2_common (.clock(clock), .in_en(r1_en), .in_d({products_d[0+:`DP_Q_LANES*QE_PROD_W], r1_product_negative[0+:`DP_Q_LANES], r1_datatype, r1_all_products_negative}), .out_q({r2_products_lo, r2_neg_lo, r2_datatype, r2_all_products_negative}));
  dp_lib_DFFE #(.WIDTH(`DP_Q_LANES * QE_PROD_W + `DP_Q_LANES))
  ff_s1_s2_e_hi (.clock(clock), .in_en(r1_en & r1_is_e), .in_d({products_d[`DP_Q_LANES*QE_PROD_W+:`DP_Q_LANES*QE_PROD_W], r1_product_negative[`DP_Q_LANES+:`DP_Q_LANES]}), .out_q({r2_products_hi_raw, r2_neg_hi_raw}));
  dp_lib_DFFE #(.WIDTH(`DP_Q_LANES * QE_EXP_W + `DP_Q_LANES + QE_EXP_W + `DP_SPECIAL_W))
  ff_s1_s2_q_meta (.clock(clock), .in_en(r1_en & ~r1_is_e), .in_d({q_exponents_d, r1_product_active, in_group_max, r1_special_flags}), .out_q({r2_q_exponents_raw, r2_product_active_raw, r2_group_anchor_raw, r2_special_raw}));
  dp_lib_DFFE #(.WIDTH(`DP_E_GUARD))
  ff_s1_s2_hif4_e2 (.clock(clock), .in_en(r1_en & r1_is_hif4), .in_d(hif4_e2_sum_d), .out_q(r2_hif4_e2_sum));

  // Read-side zero masking keeps gated registers quiescent without stale value leakage
  assign r2_products_hi      = r2_is_e  ? r2_products_hi_raw    : {(`DP_Q_LANES * QE_PROD_W){1'b0}};
  assign r2_product_negative = {(r2_is_e ? r2_neg_hi_raw : {`DP_Q_LANES{1'b0}}), r2_neg_lo};
  assign r2_q_exponents      = ~r2_is_e ? r2_q_exponents_raw    : {(`DP_Q_LANES * QE_EXP_W){1'b0}};
  assign r2_product_active   = ~r2_is_e ? r2_product_active_raw : {`DP_Q_LANES{1'b0}};
  assign r2_group_anchor     = ~r2_is_e ? r2_group_anchor_raw   : {QE_EXP_W{1'b0}};
  assign r2_special_flags    = ~r2_is_e ? r2_special_raw        : {`DP_SPECIAL_W{1'b0}};

  // ==== Stage 3: Specialized Q Alignment / E Fused Pair Sum and Ones' Complement ====
  wire [`DP_Q_LANES*LEAF_W-1:0] aligned_leaves_d;
  wire [                   2:0] cin_sum_d;
  wire [`DP_Q_LANES*LEAF_W-1:0] r3_aligned_leaves;
  wire [                   2:0] r3_cin_sum_raw;
  wire [                   2:0] r3_cin_sum;
  wire [       `DP_E_GUARD-1:0] r3_hif4_e2_sum;
  wire [     `DP_SPECIAL_W-1:0] r3_special_raw;
  wire                          r3_all_products_negative;
  wire                          r2_en;

  dp_lane_align #(
    .LOCAL_W (LOCAL_W),
    .LEAF_W  (LEAF_W),
    .QE_ONLY (1)
  ) u_local_alignment (
    .in_valid    (r2_valid),
    .in_datatype (r2_datatype),
    .in_p0       (r2_products_lo[0*QE_PROD_W+:QE_PROD_W]),
    .in_p1       (r2_products_lo[1*QE_PROD_W+:QE_PROD_W]),
    .in_p2       (r2_products_lo[2*QE_PROD_W+:QE_PROD_W]),
    .in_p3       (r2_products_lo[3*QE_PROD_W+:QE_PROD_W]),
    .in_e_hi     (r2_products_hi),
    .in_negative (r2_product_negative),
    .in_active   (r2_product_active),
    .in_anchor   (r2_group_anchor),
    .in_e0       (r2_q_exponents[0*QE_EXP_W+:QE_EXP_W]),
    .in_e1       (r2_q_exponents[1*QE_EXP_W+:QE_EXP_W]),
    .in_e2       (r2_q_exponents[2*QE_EXP_W+:QE_EXP_W]),
    .in_e3       (r2_q_exponents[3*QE_EXP_W+:QE_EXP_W]),
    .out_leaves  (aligned_leaves_d),
    .out_cin_sum (cin_sum_d)
  );

  assign r2_en = rst_n & r2_valid;

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s2_s3_valid (.clock(clock), .rst_n(rst_n), .in_d(r2_valid), .out_q(r3_valid));
  dp_lib_DFFE #(.WIDTH(`DP_TYPE_W + 1))
  ff_s2_s3_ctrl (.clock(clock), .in_en(r2_en), .in_d({r2_datatype, r2_all_products_negative}), .out_q({r3_datatype, r3_all_products_negative}));
  dp_lib_DFFE #(.WIDTH(3 + `DP_SPECIAL_W))
  ff_s2_s3_q_meta (.clock(clock), .in_en(r2_en & ~r2_is_e), .in_d({cin_sum_d, r2_special_flags}), .out_q({r3_cin_sum_raw, r3_special_raw}));
  dp_lib_DFFE #(.WIDTH(`DP_E_GUARD))
  ff_s2_s3_hif4_e2 (.clock(clock), .in_en(r2_en & r2_is_hif4), .in_d(r2_hif4_e2_sum), .out_q(r3_hif4_e2_sum));

  assign r3_cin_sum = r3_is_e ? 3'd0 : r3_cin_sum_raw;

  // Stage 3 leaf registers: E formats gate off structural low padding bits (E_LEAF_PAD)
  genvar leaf_index;
  generate
    for (leaf_index = 0; leaf_index < `DP_Q_LANES; leaf_index = leaf_index + 1) begin : g_leaf_register
      wire [  E_LEAF_W-1:0] r3_leaf_upper;
      wire [E_LEAF_PAD-1:0] r3_leaf_lower;

      dp_lib_DFFE #(.WIDTH(E_LEAF_W))
      ff_s2_s3_leaf_upper (.clock(clock), .in_en(r2_en), .in_d(aligned_leaves_d[leaf_index*LEAF_W+E_LEAF_PAD+:E_LEAF_W]), .out_q(r3_leaf_upper));
      dp_lib_DFFE #(.WIDTH(E_LEAF_PAD))
      ff_s2_s3_leaf_lower (.clock(clock), .in_en(r2_en & ~r2_is_e), .in_d(aligned_leaves_d[leaf_index*LEAF_W+:E_LEAF_PAD]), .out_q(r3_leaf_lower));

      assign r3_aligned_leaves[leaf_index*LEAF_W+:LEAF_W] = {
        r3_leaf_upper,
        (r3_is_e ? {E_LEAF_PAD{1'b0}} : r3_leaf_lower)
      };
    end
  endgenerate

  // ==== Stage 4: Flat 4:2 + 3:2 CSA, Unique CPA, and 3-Way Constant-Splice E Shift ====
  wire [       LANE_SOP_W-1:0] leaf0_ext;
  wire [       LANE_SOP_W-1:0] leaf1_ext;
  wire [       LANE_SOP_W-1:0] leaf2_ext;
  wire [       LANE_SOP_W-1:0] leaf3_ext;
  wire [       LANE_SOP_W-1:0] csa42_sum;
  wire [       LANE_SOP_W-1:0] csa42_carry;
  wire [       LANE_SOP_W-1:0] csa32_sum;
  wire [       LANE_SOP_W-1:0] csa32_carry;
  wire signed [LANE_SOP_W-1:0] lane_sum_d;
  wire [      `DP_E_GUARD-1:0] s3_lane_shift;
  wire [       LANE_SOP_W-1:0] lane_sop_d;

  assign leaf0_ext = {{2{r3_aligned_leaves[0*LEAF_W+LEAF_W-1]}}, r3_aligned_leaves[0*LEAF_W+:LEAF_W]};
  assign leaf1_ext = {{2{r3_aligned_leaves[1*LEAF_W+LEAF_W-1]}}, r3_aligned_leaves[1*LEAF_W+:LEAF_W]};
  assign leaf2_ext = {{2{r3_aligned_leaves[2*LEAF_W+LEAF_W-1]}}, r3_aligned_leaves[2*LEAF_W+:LEAF_W]};
  assign leaf3_ext = {{2{r3_aligned_leaves[3*LEAF_W+LEAF_W-1]}}, r3_aligned_leaves[3*LEAF_W+:LEAF_W]};

  dp_csa_4to2 #(
    .W (LANE_SOP_W)
  ) u_leaf_csa42 (
    .in_a      (leaf0_ext),
    .in_b      (leaf1_ext),
    .in_c      (leaf2_ext),
    .in_d      (leaf3_ext),
    .out_sum   (csa42_sum),
    .out_carry (csa42_carry)
  );

  dp_csa_3to2 #(
    .W (LANE_SOP_W)
  ) u_cin_csa32 (
    .in_a      (csa42_sum),
    .in_b      (csa42_carry),
    .in_c      ({{(LANE_SOP_W - 3){1'b0}}, r3_cin_sum}),
    .out_sum   (csa32_sum),
    .out_carry (csa32_carry)
  );

  assign lane_sum_d    = $signed(csa32_sum + csa32_carry);
  assign s3_lane_shift = r3_is_hif4 ? r3_hif4_e2_sum :
                         r3_is_e    ? 2'd2 :
                                      2'd0;
  assign lane_sop_d    = (s3_lane_shift == 2'd2) ? {lane_sum_d[LANE_SOP_W-3:0], 2'b00} :
                         (s3_lane_shift == 2'd1) ? {lane_sum_d[LANE_SOP_W-2:0], 1'b0} :
                                                   lane_sum_d;

  // Stage 4 precision-gated output registers (E gates off low 16b trailing zeros and Q specials)
  wire                    r3_en;
  wire [    SOP_HI_W-1:0] r4_sop_hi;
  wire [  E_LEAF_PAD-1:0] r4_sop_lo;
  wire                    r4_is_e;
  wire [`DP_SPECIAL_W-1:0] r4_special_raw;

  assign r3_en = rst_n & r3_valid;

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s3_s4_valid (.clock(clock), .rst_n(rst_n), .in_d(r3_valid), .out_q(r4_valid));
  dp_lib_DFFE #(.WIDTH(SOP_HI_W + 2))
  ff_s3_s4_sop_hi (.clock(clock), .in_en(r3_en), .in_d({lane_sop_d[LANE_SOP_W-1:E_LEAF_PAD], r3_is_e, r3_all_products_negative}), .out_q({r4_sop_hi, r4_is_e, out_all_negative}));
  dp_lib_DFFE #(.WIDTH(E_LEAF_PAD + `DP_SPECIAL_W))
  ff_s3_s4_q_lo (.clock(clock), .in_en(r3_en & ~r3_is_e), .in_d({lane_sop_d[E_LEAF_PAD-1:0], r3_special_raw}), .out_q({r4_sop_lo, r4_special_raw}));

  assign out_valid   = r4_valid;
  assign out_sop     = $signed({r4_sop_hi, (~r4_is_e ? r4_sop_lo : {E_LEAF_PAD{1'b0}})});
  assign out_special = ~r4_is_e ? r4_special_raw : {`DP_SPECIAL_W{1'b0}};

endmodule
