`include "dp_defs.vh"

// Stage 3 combinational local alignment: maps compact S2 products and group anchor into 4 signed leaves.
// - Slots 0..1 use 22b/9b THQ/HQ shifters (or 8b/6b in QE_ONLY); slots 2..3 use narrow 8b/6b Q shifters.
// - Eliminates dynamic variable left-shifters via static MSB alignment into dp_rtz_shift.
// - Uses pure 1-level XOR ones-complement in S3 and exports 3-bit out_cin_sum for S4 CSA injection
//   (eliminating all 4x 28b S3 incrementers while preserving INT8 [11:0] zero-padding gating).
// - Fuses FP4 (+/-a +/- b) into one 10b adder.
//
// Output leaf formats (P = LOCAL_W - 2, default 25):
// Precision                    | S | I  | F
// ---------------------------- | - | -- | ----
// TF32 / FP16 / BF16 / MXFP8/6 | 1 | 2  | P     (ones-comp + out_cin_sum at bit 0)
// MXFP4 / NVFP4 pair (bypass)  | 1 | 9  | P-7   (exact two's-comp, cin=0)
// HiF4 pair (bypass)           | 1 | 7  | P-5   (exact two's-comp, cin=0)
// INT8 (bypass)                | 1 | 15 | P-13  (ones-comp on [27:12] + out_cin_sum at bit 12)
module dp_lane_align #(
  parameter integer LOCAL_W = `DP_DEFAULT_LOCAL_W,
  parameter integer LEAF_W  = LOCAL_W + 1,
  parameter integer QE_ONLY = 0, // 1 prunes T/H/INT8 paths and shrinks all 4 shifters to 8b/6b
  parameter integer P_HI_W  = (QE_ONLY != 0) ? (2 * `DP_MUL_LO) : `DP_PRODUCT_W,
  parameter integer P_MID_W = (QE_ONLY != 0) ? (2 * `DP_MUL_LO) : (`DP_INT_PRODUCT_W - 1),
  parameter integer E_HI_W  = (QE_ONLY != 0) ? (`DP_Q_EXP_W + 1) : `DP_PRODUCT_EXP_W
) (
  input  wire                          in_valid,
  input  wire [`DP_TYPE_W-1:0]         in_datatype,

  // Compact S2 product magnitudes (2x P_HI_W + 2x P_MID_W + 4x 8b E-upper)
  input  wire [P_HI_W-1:0]             in_p0,
  input  wire [P_HI_W-1:0]             in_p1,
  input  wire [P_MID_W-1:0]            in_p2,
  input  wire [P_MID_W-1:0]            in_p3,
  input  wire [4*2*`DP_MUL_LO-1:0]     in_e_hi,

  // S2 product signs, T/H/Q active mask (slots 0..3), and compact exponent inputs
  input  wire [`DP_E_LANES-1:0]        in_negative,
  input  wire [`DP_Q_LANES-1:0]        in_active,
  input  wire [E_HI_W-1:0]             in_anchor,
  input  wire [E_HI_W-1:0]             in_e0,
  input  wire [E_HI_W-1:0]             in_e1,
  input  wire [`DP_Q_EXP_W:0]          in_e2,
  input  wire [`DP_Q_EXP_W:0]          in_e3,

  // Four leaves (ones-comp for Float/INT8, two's-comp for E) and 3-bit delayed +1 carry sum (0..4)
  output wire [`DP_Q_LANES*LEAF_W-1:0] out_leaves,
  output wire [2:0]                    out_cin_sum
);

  localparam integer E_PRODUCT_W = 2 * `DP_MUL_LO;
  localparam integer Q_EXP_SUM_W = `DP_Q_EXP_W + 1;

  // 1. Single-copy format family decoding
  wire is_tf32;
  wire is_fp16;
  wire is_bf16;
  wire is_q;
  wire is_e;
  wire is_int8;
  wire select_pair;

  assign is_tf32     = (QE_ONLY == 0) & (in_datatype == `DP_DT_TF32);
  assign is_fp16     = (QE_ONLY == 0) & (in_datatype == `DP_DT_FP16);
  assign is_bf16     = (QE_ONLY == 0) & (in_datatype == `DP_DT_BF16);
  assign is_q        = (in_datatype == `DP_DT_MX8_E4M3) |
                       (in_datatype == `DP_DT_MX8_E5M2) |
                       (in_datatype == `DP_DT_MX6_E3M2) |
                       (in_datatype == `DP_DT_MX6_E2M3);
  assign is_e        = (in_datatype == `DP_DT_MXFP4) |
                       (in_datatype == `DP_DT_NVFP4) |
                       (in_datatype == `DP_DT_HIF4);
  assign is_int8     = (QE_ONLY == 0) & (in_datatype == `DP_DT_INT8);
  assign select_pair = in_valid & is_e;

  // 2. Per-leaf alignment, fused FP4 pair sum, and pure-XOR ones-complement
  wire [`DP_Q_LANES-1:0] leaf_cin;

  genvar pair_index;
  generate
    for (pair_index = 0; pair_index < `DP_Q_LANES; pair_index = pair_index + 1) begin : g_align
      wire                            slot_used;
      wire                            select_float;
      wire [E_PRODUCT_W-1:0]          e_mag_a;
      wire [E_PRODUCT_W-1:0]          e_mag_b;

      assign slot_used    = (pair_index == 0) ? 1'b1 :
                            (pair_index == 1) ? ~is_tf32 :
                                                (is_q | is_int8);
      assign select_float = in_valid & ~is_e & ~is_int8 & slot_used & in_active[pair_index];

      // Route compact E products to the 4 pairs: (p0,p1), (p2,p3), (e4,e5), (e6,e7)
      if (pair_index == 0) begin : g_e_pair0
        assign e_mag_a = in_p0[E_PRODUCT_W-1:0];
        assign e_mag_b = in_p1[E_PRODUCT_W-1:0];
      end else if (pair_index == 1) begin : g_e_pair1
        assign e_mag_a = in_p2[E_PRODUCT_W-1:0];
        assign e_mag_b = in_p3[E_PRODUCT_W-1:0];
      end else if (pair_index == 2) begin : g_e_pair2
        assign e_mag_a = in_e_hi[0*E_PRODUCT_W+:E_PRODUCT_W];
        assign e_mag_b = in_e_hi[1*E_PRODUCT_W+:E_PRODUCT_W];
      end else begin : g_e_pair3
        assign e_mag_a = in_e_hi[2*E_PRODUCT_W+:E_PRODUCT_W];
        assign e_mag_b = in_e_hi[3*E_PRODUCT_W+:E_PRODUCT_W];
      end

      // 2a. Fused 1-adder FP4 pair sum: (+/-a +/- b) = a_inv + b_inv + {neg_a & neg_b, neg_a ^ neg_b}
      wire                           neg_a;
      wire                           neg_b;
      wire [`DP_E_PAIR_W-1:0]        a_ext;
      wire [`DP_E_PAIR_W-1:0]        b_ext;
      wire [`DP_E_PAIR_W-1:0]        a_inv;
      wire [`DP_E_PAIR_W-1:0]        b_inv;
      wire [`DP_E_PAIR_W-1:0]        pair_csa_sum;
      wire [`DP_E_PAIR_W-1:0]        pair_csa_carry;
      wire signed [`DP_E_PAIR_W-1:0] pair_sum;
      wire signed [LEAF_W-1:0]       pair_leaf;

      assign neg_a     = select_pair & in_negative[2*pair_index];
      assign neg_b     = select_pair & in_negative[2*pair_index+1];
      assign a_ext     = select_pair ? {{(`DP_E_PAIR_W - E_PRODUCT_W){1'b0}}, e_mag_a} : {`DP_E_PAIR_W{1'b0}};
      assign b_ext     = select_pair ? {{(`DP_E_PAIR_W - E_PRODUCT_W){1'b0}}, e_mag_b} : {`DP_E_PAIR_W{1'b0}};
      assign a_inv     = neg_a ? ~a_ext : a_ext;
      assign b_inv     = neg_b ? ~b_ext : b_ext;
      dp_csa_3to2 #(.W(`DP_E_PAIR_W)) u_pair_compress (
        .in_a      (a_inv),
        .in_b      (b_inv),
        .in_c      ({{(`DP_E_PAIR_W - 2){1'b0}}, (neg_a & neg_b), (neg_a ^ neg_b)}),
        .out_sum   (pair_csa_sum),
        .out_carry (pair_csa_carry)
      );

      dp_fast_add #(.W(`DP_E_PAIR_W)) u_pair_add (
        .in_a     (pair_csa_sum),
        .in_b     (pair_csa_carry),
        .in_carry (1'b0),
        .out_sum  (pair_sum)
      );

      // for fp4 add 2 sign bits, for int8 add 16 sign bits, for others add 0 sign bits so fp4 has 2sign more bits.
      assign pair_leaf = {
        {`DP_E_GUARD{pair_sum[`DP_E_PAIR_W-1]}},
        pair_sum,
        {(LEAF_W - `DP_E_PAIR_W - `DP_E_GUARD){1'b0}}
      };

      // 2b. Specialized MSB-aligned RTZ right-shifter (22b/9b for THQ/HQ; 8b/6b for Q-Align)
      wire [LOCAL_W-1:0] shifted;

      if ((pair_index < 2) && (QE_ONLY == 0)) begin : g_thq_shift
        wire [`DP_PRODUCT_W-1:0]     prod_wide;
        wire [`DP_PRODUCT_W-1:0]     shift_in_22;
        wire [`DP_PRODUCT_EXP_W-1:0] exp_wide;
        wire [`DP_PRODUCT_EXP_W-1:0] delta_9;

        assign prod_wide   = (pair_index == 0) ? in_p0 : in_p1;
        assign exp_wide    = (pair_index == 0) ? in_e0 : in_e1;

        // Static MSB alignment to bit LOCAL_W-1 (zero variable left-shifters)
        assign shift_in_22 = select_float ? {
          is_q ? prod_wide[7:0] : (is_bf16 ? prod_wide[15:8] : prod_wide[21:14]),
          is_q ? 8'd0           : (is_bf16 ? prod_wide[7:0]  : prod_wide[13:6]),
          (is_tf32 | is_fp16)   ? prod_wide[5:0] : 6'd0
        } : {`DP_PRODUCT_W{1'b0}};
        dp_fast_add #(.W(`DP_PRODUCT_EXP_W)) u_alignment_delta (
          .in_a     (in_anchor),
          .in_b     (~exp_wide),
          .in_carry (1'b1),
          .out_sum  (delta_9)
        );

        dp_rtz_shift #(
          .W       (LOCAL_W),
          .SHIFT_W (`DP_PRODUCT_EXP_W),
          .IN_W    (`DP_PRODUCT_W)
        ) u_local_align_shift (
          .in_magnitude  (shift_in_22),
          .in_shift      (delta_9),
          .out_magnitude (shifted)
        );
      end else begin : g_q_shift
        wire [E_PRODUCT_W-1:0] shift_in_8;
        wire [Q_EXP_SUM_W-1:0] exp_q;
        wire [Q_EXP_SUM_W-1:0] delta_6;

        assign shift_in_8 = select_float ? (
          (pair_index == 0) ? in_p0[E_PRODUCT_W-1:0] :
          (pair_index == 1) ? in_p1[E_PRODUCT_W-1:0] :
          (pair_index == 2) ? in_p2[E_PRODUCT_W-1:0] :
                              in_p3[E_PRODUCT_W-1:0]
        ) : {E_PRODUCT_W{1'b0}};
        assign exp_q      = (pair_index == 0) ? in_e0[Q_EXP_SUM_W-1:0] :
                            (pair_index == 1) ? in_e1[Q_EXP_SUM_W-1:0] :
                            (pair_index == 2) ? in_e2 :
                                                in_e3;
        assign delta_6    = in_anchor[Q_EXP_SUM_W-1:0] - exp_q;

        dp_rtz_shift #(
          .W       (LOCAL_W),
          .SHIFT_W (Q_EXP_SUM_W),
          .IN_W    (E_PRODUCT_W)
        ) u_local_align_shift (
          .in_magnitude  (shift_in_8),
          .in_shift      (delta_6),
          .out_magnitude (shifted)
        );
      end

      // 2c. Pure 1-level XOR ones-complement (delayed +1 carry exported via leaf_cin for S4 CSA)
      // INT8 inverts only [27:12] so [11:0] stays 0 (preserving S3 INT8 clock gating; +1 injected at bit 12).
      wire                     sign_en;
      wire signed [LEAF_W-1:0] ones_comp_leaf;

      if (QE_ONLY == 0) begin : g_float_int_sign
        wire        select_int8;
        wire [14:0] int_mag_15;

        assign select_int8    = in_valid & is_int8 & slot_used;
        assign int_mag_15     = (pair_index == 0) ? in_p0[14:0] :
                                (pair_index == 1) ? in_p1[14:0] :
                                (pair_index == 2) ? in_p2[14:0] :
                                                    in_p3[14:0];
        assign sign_en        = (select_float | select_int8) & in_negative[pair_index];
        assign ones_comp_leaf = select_int8 ?
                                $signed({(sign_en ? ~{1'b0, int_mag_15} : {1'b0, int_mag_15}), {(LOCAL_W - 15){1'b0}}}) :
                                $signed(sign_en ? ~{1'b0, shifted} : {1'b0, shifted});
      end else begin : g_float_only_sign
        assign sign_en        = select_float & in_negative[pair_index];
        assign ones_comp_leaf = $signed(sign_en ? ~{1'b0, shifted} : {1'b0, shifted});
      end

      assign leaf_cin[pair_index]                  = select_pair ? 1'b0 : sign_en;
      assign out_leaves[pair_index*LEAF_W+:LEAF_W] = select_pair ? pair_leaf : ones_comp_leaf;
    end
  endgenerate

  assign out_cin_sum = {2'b00, leaf_cin[0]} + {2'b00, leaf_cin[1]} +
                       {2'b00, leaf_cin[2]} + {2'b00, leaf_cin[3]};

endmodule
