`include "dp_defs.vh"

// Stage 1 dual-operand A/B lane unpacker (unified for All-format dp_top and QE-only dp_lane_qe).
// Composes pure-combinational decode primitives (dp_decode_th_int / dp_decode_q_byte / dp_decode_e_nibble),
// performs pre-S1 elementwise A/B pairing (21 paired FFs), and bundles same-enable S1 DFFE banks.
module dp_lane_unpack #(
  parameter integer QE_ONLY          = 0, // 1 removes T/H/INT8 decode paths statically (serves QE lanes)
  parameter integer PRECISION_GATING = 1  // 1 enables per-format split-field S1 clock gating
) (
  input  wire                         clock,
  input  wire                         rst_n,

  // S0 request, S0/S1 datatype (write-gating / read-zero-restoration), and packed A/B operands
  input  wire                         in_valid,
  input  wire [`DP_TYPE_W-1:0]        in_s0_datatype,
  input  wire [`DP_TYPE_W-1:0]        in_s1_datatype,
  input  wire [`DP_LANE_W-1:0]        in_a,
  input  wire [`DP_LANE_W-1:0]        in_b,
  input  wire [1:0]                   in_e1_a,
  input  wire [1:0]                   in_e1_b,
  input  wire                         in_e2_a,
  input  wire                         in_e2_b,

  // S1 registered compact A/B mantissa and exponent outputs
  output wire [`DP_UNPACK_MANT_W-1:0] out_a_mantissas,
  output wire [`DP_UNPACK_MANT_W-1:0] out_b_mantissas,
  output wire [`DP_UNPACK_EXP_W-1:0]  out_a_exponents,
  output wire [`DP_UNPACK_EXP_W-1:0]  out_b_exponents,

  // S1 registered paired product sign, T/H/Q activity (slots 0..3 only), and special summary
  output wire [`DP_E_LANES-1:0]       out_product_negative,
  output wire [`DP_Q_LANES-1:0]       out_product_active,
  output wire [`DP_SPECIAL_W-1:0]     out_special,
  output wire                         out_all_negative
);

  // 1. Single-copy S0/S1 format predicates shared across both operands and paired sideband
  wire s0_is_tf32;
  wire s0_is_fp16;
  wire s0_is_bf16;
  wire s0_is_th;
  wire s0_is_q;
  wire s0_is_e;
  wire s0_is_hif4;
  wire s0_is_int8;
  wire s0_has_special;
  wire s0_need_mant_mid3;
  wire s0_need_mant_hi5;

  wire s1_is_tf32;
  wire s1_is_fp16;
  wire s1_is_bf16;
  wire s1_is_th;
  wire s1_is_e;
  wire s1_is_hif4;
  wire s1_is_int8;
  wire s1_has_special;
  wire s1_need_mant_mid3;
  wire s1_need_mant_hi5;

  assign s0_is_tf32        = (QE_ONLY == 0) & (in_s0_datatype == `DP_DT_TF32);
  assign s0_is_fp16        = (QE_ONLY == 0) & (in_s0_datatype == `DP_DT_FP16);
  assign s0_is_bf16        = (QE_ONLY == 0) & (in_s0_datatype == `DP_DT_BF16);
  assign s0_is_th          = s0_is_tf32 | s0_is_fp16 | s0_is_bf16;
  assign s0_is_q           = (in_s0_datatype == `DP_DT_MX8_E4M3) |
                             (in_s0_datatype == `DP_DT_MX8_E5M2) |
                             (in_s0_datatype == `DP_DT_MX6_E3M2) |
                             (in_s0_datatype == `DP_DT_MX6_E2M3);
  assign s0_is_e           = (in_s0_datatype == `DP_DT_MXFP4) |
                             (in_s0_datatype == `DP_DT_NVFP4) |
                             (in_s0_datatype == `DP_DT_HIF4);
  assign s0_is_hif4        = (in_s0_datatype == `DP_DT_HIF4);
  assign s0_is_int8        = (QE_ONLY == 0) & (in_s0_datatype == `DP_DT_INT8);
  assign s0_has_special    = s0_is_th |
                             (in_s0_datatype == `DP_DT_MX8_E4M3) |
                             (in_s0_datatype == `DP_DT_MX8_E5M2);
  assign s0_need_mant_mid3 = s0_is_tf32 | s0_is_fp16 | s0_is_e | s0_is_int8;
  assign s0_need_mant_hi5  = s0_is_e | s0_is_int8;

  assign s1_is_tf32        = (QE_ONLY == 0) & (in_s1_datatype == `DP_DT_TF32);
  assign s1_is_fp16        = (QE_ONLY == 0) & (in_s1_datatype == `DP_DT_FP16);
  assign s1_is_bf16        = (QE_ONLY == 0) & (in_s1_datatype == `DP_DT_BF16);
  assign s1_is_th          = s1_is_tf32 | s1_is_fp16 | s1_is_bf16;
  assign s1_is_e           = (in_s1_datatype == `DP_DT_MXFP4) |
                             (in_s1_datatype == `DP_DT_NVFP4) |
                             (in_s1_datatype == `DP_DT_HIF4);
  assign s1_is_hif4        = (in_s1_datatype == `DP_DT_HIF4);
  assign s1_is_int8        = (QE_ONLY == 0) & (in_s1_datatype == `DP_DT_INT8);
  assign s1_has_special    = s1_is_th |
                             (in_s1_datatype == `DP_DT_MX8_E4M3) |
                             (in_s1_datatype == `DP_DT_MX8_E5M2);
  assign s1_need_mant_mid3 = s1_is_tf32 | s1_is_fp16 | s1_is_e | s1_is_int8;
  assign s1_need_mant_hi5  = s1_is_e | s1_is_int8;

  // 2. Pure combinational A/B decoding composed from shared Q, E, and T/H/INT8 primitives
  wire [`DP_HALF_W-1:0]            a_mantissas_d [0:`DP_LANES-1];
  wire [`DP_HALF_W-1:0]            b_mantissas_d [0:`DP_LANES-1];
  wire [`DP_UNPACK_ATOM_EXP_W-1:0] a_exponents_d [0:`DP_LANES-1];
  wire [`DP_UNPACK_ATOM_EXP_W-1:0] b_exponents_d [0:`DP_LANES-1];
  wire [`DP_UNPACK_SIGN_W-1:0]     a_signs_d;
  wire [`DP_UNPACK_SIGN_W-1:0]     b_signs_d;
  wire [`DP_UNPACK_CLASS_W-1:0]    a_classes_d;
  wire [`DP_UNPACK_CLASS_W-1:0]    b_classes_d;
  wire [`DP_Q_LANES-1:0]           a_signaling_d;
  wire [`DP_Q_LANES-1:0]           b_signaling_d;

  genvar atom_index;
  genvar slot_index;
  generate
    for (atom_index = 0; atom_index < `DP_LANES; atom_index = atom_index + 1) begin : g_atom
      wire                               atom_is_th;
      wire [`DP_HALF_W-1:0]              a_th_mant;
      wire [`DP_HALF_W-1:0]              b_th_mant;
      wire [`DP_UNPACK_ATOM_EXP_W-1:0]   a_th_exp;
      wire [`DP_UNPACK_ATOM_EXP_W-1:0]   b_th_exp;
      wire [`DP_UNPACK_ATOM_SIGN_W-1:0]  a_th_sign;
      wire [`DP_UNPACK_ATOM_SIGN_W-1:0]  b_th_sign;
      wire [`DP_UNPACK_ATOM_CLASS_W-1:0] a_th_cls;
      wire [`DP_UNPACK_ATOM_CLASS_W-1:0] b_th_cls;
      wire [`DP_UNPACK_ATOM_Q_LANES-1:0] a_th_sig;
      wire [`DP_UNPACK_ATOM_Q_LANES-1:0] b_th_sig;
      wire [`DP_HALF_W-1:0]              a_int_mant;
      wire [`DP_HALF_W-1:0]              b_int_mant;
      wire [`DP_UNPACK_ATOM_CLASS_W-1:0] a_int_cls;
      wire [`DP_UNPACK_ATOM_CLASS_W-1:0] b_int_cls;

      wire [`DP_HALF_W-1:0]              a_q_mant;
      wire [`DP_HALF_W-1:0]              b_q_mant;
      wire [`DP_UNPACK_ATOM_EXP_W-1:0]   a_q_exp;
      wire [`DP_UNPACK_ATOM_EXP_W-1:0]   b_q_exp;
      wire [`DP_UNPACK_ATOM_SIGN_W-1:0]  a_q_sign;
      wire [`DP_UNPACK_ATOM_SIGN_W-1:0]  b_q_sign;
      wire [`DP_UNPACK_ATOM_CLASS_W-1:0] a_q_cls;
      wire [`DP_UNPACK_ATOM_CLASS_W-1:0] b_q_cls;
      wire [`DP_UNPACK_ATOM_Q_LANES-1:0] a_q_sig;
      wire [`DP_UNPACK_ATOM_Q_LANES-1:0] b_q_sig;

      wire [`DP_HALF_W-1:0]              a_e_mant;
      wire [`DP_HALF_W-1:0]              b_e_mant;
      wire [`DP_UNPACK_ATOM_EXP_W-1:0]   a_e_exp;
      wire [`DP_UNPACK_ATOM_EXP_W-1:0]   b_e_exp;
      wire [`DP_UNPACK_ATOM_SIGN_W-1:0]  a_e_sign;
      wire [`DP_UNPACK_ATOM_SIGN_W-1:0]  b_e_sign;
      wire [`DP_UNPACK_ATOM_CLASS_W-1:0] a_e_cls;
      wire [`DP_UNPACK_ATOM_CLASS_W-1:0] b_e_cls;

      assign atom_is_th = ((atom_index == 0) & s0_is_tf32) | s0_is_fp16 | s0_is_bf16;

      // 2a. T/H and signed INT8 half-lane decode (omitted statically when QE_ONLY = 1)
      if (QE_ONLY == 0) begin : g_th_int
        dp_decode_th_int #(.ATOM_INDEX(atom_index)) u_th_int_a (
          .in_data          (in_a),
          .in_datatype      (in_s0_datatype),
          .out_th_mantissa  (a_th_mant),
          .out_th_exponent  (a_th_exp),
          .out_th_sign      (a_th_sign),
          .out_th_class     (a_th_cls),
          .out_th_signaling (a_th_sig),
          .out_int_mantissa (a_int_mant),
          .out_int_class    (a_int_cls)
        );
        dp_decode_th_int #(.ATOM_INDEX(atom_index)) u_th_int_b (
          .in_data          (in_b),
          .in_datatype      (in_s0_datatype),
          .out_th_mantissa  (b_th_mant),
          .out_th_exponent  (b_th_exp),
          .out_th_sign      (b_th_sign),
          .out_th_class     (b_th_cls),
          .out_th_signaling (b_th_sig),
          .out_int_mantissa (b_int_mant),
          .out_int_class    (b_int_cls)
        );
      end else begin : g_no_th_int
        assign a_th_mant  = {`DP_HALF_W{1'b0}};
        assign b_th_mant  = {`DP_HALF_W{1'b0}};
        assign a_th_exp   = {`DP_UNPACK_ATOM_EXP_W{1'b0}};
        assign b_th_exp   = {`DP_UNPACK_ATOM_EXP_W{1'b0}};
        assign a_th_sign  = {`DP_UNPACK_ATOM_SIGN_W{1'b0}};
        assign b_th_sign  = {`DP_UNPACK_ATOM_SIGN_W{1'b0}};
        assign a_th_cls   = {`DP_UNPACK_ATOM_CLASS_W{1'b0}};
        assign b_th_cls   = {`DP_UNPACK_ATOM_CLASS_W{1'b0}};
        assign a_th_sig   = {`DP_UNPACK_ATOM_Q_LANES{1'b0}};
        assign b_th_sig   = {`DP_UNPACK_ATOM_Q_LANES{1'b0}};
        assign a_int_mant = {`DP_HALF_W{1'b0}};
        assign b_int_mant = {`DP_HALF_W{1'b0}};
        assign a_int_cls  = {`DP_UNPACK_ATOM_CLASS_W{1'b0}};
        assign b_int_cls  = {`DP_UNPACK_ATOM_CLASS_W{1'b0}};
      end

      // 2b. Q-family byte decode (2 slots per atom)
      for (slot_index = 0; slot_index < `DP_UNPACK_ATOM_Q_LANES; slot_index = slot_index + 1) begin : g_q_slot
        localparam integer Q_LSB = (atom_index * `DP_UNPACK_ATOM_Q_LANES + slot_index) * `DP_QUARTER_W;

        dp_decode_q_byte u_q_a (
          .in_byte       (in_a[Q_LSB+:`DP_QUARTER_W]),
          .in_datatype   (in_s0_datatype),
          .out_magnitude (a_q_mant[slot_index*`DP_MUL_LO+:`DP_MUL_LO]),
          .out_exponent  (a_q_exp[slot_index*`DP_Q_EXP_W+:`DP_Q_EXP_W]),
          .out_sign      (a_q_sign[slot_index]),
          .out_class     (a_q_cls[slot_index*`DP_NUM_CLASS_W+:`DP_NUM_CLASS_W]),
          .out_signaling (a_q_sig[slot_index])
        );
        dp_decode_q_byte u_q_b (
          .in_byte       (in_b[Q_LSB+:`DP_QUARTER_W]),
          .in_datatype   (in_s0_datatype),
          .out_magnitude (b_q_mant[slot_index*`DP_MUL_LO+:`DP_MUL_LO]),
          .out_exponent  (b_q_exp[slot_index*`DP_Q_EXP_W+:`DP_Q_EXP_W]),
          .out_sign      (b_q_sign[slot_index]),
          .out_class     (b_q_cls[slot_index*`DP_NUM_CLASS_W+:`DP_NUM_CLASS_W]),
          .out_signaling (b_q_sig[slot_index])
        );
      end
      assign a_q_mant[`DP_HALF_W-1:`DP_UNPACK_ATOM_Q_LANES*`DP_MUL_LO]                = {(`DP_HALF_W - `DP_UNPACK_ATOM_Q_LANES * `DP_MUL_LO){1'b0}};
      assign b_q_mant[`DP_HALF_W-1:`DP_UNPACK_ATOM_Q_LANES*`DP_MUL_LO]                = {(`DP_HALF_W - `DP_UNPACK_ATOM_Q_LANES * `DP_MUL_LO){1'b0}};
      assign a_q_sign[`DP_UNPACK_ATOM_SIGN_W-1:`DP_UNPACK_ATOM_Q_LANES]               = {(`DP_UNPACK_ATOM_SIGN_W - `DP_UNPACK_ATOM_Q_LANES){1'b0}};
      assign b_q_sign[`DP_UNPACK_ATOM_SIGN_W-1:`DP_UNPACK_ATOM_Q_LANES]               = {(`DP_UNPACK_ATOM_SIGN_W - `DP_UNPACK_ATOM_Q_LANES){1'b0}};
      assign a_q_cls[`DP_UNPACK_ATOM_CLASS_W-1:`DP_UNPACK_ATOM_Q_LANES*`DP_NUM_CLASS_W] = {(`DP_UNPACK_ATOM_CLASS_W - `DP_UNPACK_ATOM_Q_LANES * `DP_NUM_CLASS_W){1'b0}};
      assign b_q_cls[`DP_UNPACK_ATOM_CLASS_W-1:`DP_UNPACK_ATOM_Q_LANES*`DP_NUM_CLASS_W] = {(`DP_UNPACK_ATOM_CLASS_W - `DP_UNPACK_ATOM_Q_LANES * `DP_NUM_CLASS_W){1'b0}};

      // 2c. E-family nibble decode (4 slots per atom; HiF4 e2 stored on atom 0 bit 0 only)
      for (slot_index = 0; slot_index < `DP_UNPACK_ATOM_SIGN_W; slot_index = slot_index + 1) begin : g_e_slot
        localparam integer E_LSB = (atom_index * `DP_UNPACK_ATOM_SIGN_W + slot_index) * `DP_EIGHTH_W;

        dp_decode_e_nibble u_e_a (
          .in_nibble     (in_a[E_LSB+:`DP_EIGHTH_W]),
          .in_is_hif4    (s0_is_hif4),
          .in_e1         (in_e1_a[atom_index]),
          .out_magnitude (a_e_mant[slot_index*`DP_MUL_LO+:`DP_MUL_LO]),
          .out_sign      (a_e_sign[slot_index])
        );
        dp_decode_e_nibble u_e_b (
          .in_nibble     (in_b[E_LSB+:`DP_EIGHTH_W]),
          .in_is_hif4    (s0_is_hif4),
          .in_e1         (in_e1_b[atom_index]),
          .out_magnitude (b_e_mant[slot_index*`DP_MUL_LO+:`DP_MUL_LO]),
          .out_sign      (b_e_sign[slot_index])
        );
        assign a_e_cls[slot_index*`DP_NUM_CLASS_W+:`DP_NUM_CLASS_W] =
          (|a_e_mant[slot_index*`DP_MUL_LO+:`DP_MUL_LO]) ? `DP_CLASS_FINITE : `DP_CLASS_ZERO;
        assign b_e_cls[slot_index*`DP_NUM_CLASS_W+:`DP_NUM_CLASS_W] =
          (|b_e_mant[slot_index*`DP_MUL_LO+:`DP_MUL_LO]) ? `DP_CLASS_FINITE : `DP_CLASS_ZERO;
      end
      assign a_e_exp = (atom_index == 0) ?
                       {{(`DP_UNPACK_ATOM_EXP_W - 1){1'b0}}, (s0_is_hif4 & in_e2_a)} :
                       {`DP_UNPACK_ATOM_EXP_W{1'b0}};
      assign b_e_exp = (atom_index == 0) ?
                       {{(`DP_UNPACK_ATOM_EXP_W - 1){1'b0}}, (s0_is_hif4 & in_e2_b)} :
                       {`DP_UNPACK_ATOM_EXP_W{1'b0}};

      // 2d. Family-level output selection (Q and INT8 share byte-MSB signs)
      assign a_mantissas_d[atom_index] = atom_is_th ? a_th_mant  :
                                         s0_is_q    ? a_q_mant   :
                                         s0_is_e    ? a_e_mant   :
                                         s0_is_int8 ? a_int_mant :
                                                      {`DP_HALF_W{1'b0}};
      assign b_mantissas_d[atom_index] = atom_is_th ? b_th_mant  :
                                         s0_is_q    ? b_q_mant   :
                                         s0_is_e    ? b_e_mant   :
                                         s0_is_int8 ? b_int_mant :
                                                      {`DP_HALF_W{1'b0}};
      assign a_exponents_d[atom_index] = atom_is_th ? a_th_exp :
                                         s0_is_q    ? a_q_exp  :
                                         s0_is_e    ? a_e_exp  :
                                                      {`DP_UNPACK_ATOM_EXP_W{1'b0}};
      assign b_exponents_d[atom_index] = atom_is_th ? b_th_exp :
                                         s0_is_q    ? b_q_exp  :
                                         s0_is_e    ? b_e_exp  :
                                                      {`DP_UNPACK_ATOM_EXP_W{1'b0}};

      assign a_signs_d[atom_index*`DP_UNPACK_ATOM_SIGN_W+:`DP_UNPACK_ATOM_SIGN_W] =
        atom_is_th             ? a_th_sign :
        (s0_is_q | s0_is_int8) ? a_q_sign  :
        s0_is_e                ? a_e_sign  :
                                 {`DP_UNPACK_ATOM_SIGN_W{1'b0}};
      assign b_signs_d[atom_index*`DP_UNPACK_ATOM_SIGN_W+:`DP_UNPACK_ATOM_SIGN_W] =
        atom_is_th             ? b_th_sign :
        (s0_is_q | s0_is_int8) ? b_q_sign  :
        s0_is_e                ? b_e_sign  :
                                 {`DP_UNPACK_ATOM_SIGN_W{1'b0}};

      assign a_classes_d[atom_index*`DP_UNPACK_ATOM_CLASS_W+:`DP_UNPACK_ATOM_CLASS_W] =
        atom_is_th ? a_th_cls  :
        s0_is_q    ? a_q_cls   :
        s0_is_e    ? a_e_cls   :
        s0_is_int8 ? a_int_cls :
                     {`DP_UNPACK_ATOM_CLASS_W{1'b0}};
      assign b_classes_d[atom_index*`DP_UNPACK_ATOM_CLASS_W+:`DP_UNPACK_ATOM_CLASS_W] =
        atom_is_th ? b_th_cls  :
        s0_is_q    ? b_q_cls   :
        s0_is_e    ? b_e_cls   :
        s0_is_int8 ? b_int_cls :
                     {`DP_UNPACK_ATOM_CLASS_W{1'b0}};

      assign a_signaling_d[atom_index*`DP_UNPACK_ATOM_Q_LANES+:`DP_UNPACK_ATOM_Q_LANES] =
        atom_is_th ? a_th_sig :
        s0_is_q    ? a_q_sig  :
                     {`DP_UNPACK_ATOM_Q_LANES{1'b0}};
      assign b_signaling_d[atom_index*`DP_UNPACK_ATOM_Q_LANES+:`DP_UNPACK_ATOM_Q_LANES] =
        atom_is_th ? b_th_sig :
        s0_is_q    ? b_q_sig  :
                     {`DP_UNPACK_ATOM_Q_LANES{1'b0}};
    end
  endgenerate

  // 3. Pre-S1 elementwise A/B pairing and special-value reduction
  // Pairing precedes OR reduction so Inf on one element and Zero on another never alias to 0*Inf.
  wire [`DP_E_LANES-1:0]   product_negative_d;
  wire [`DP_Q_LANES-1:0]   product_active_d;
  wire [`DP_E_LANES-1:0]   nan_sources;
  wire [`DP_E_LANES-1:0]   invalid_sources;
  wire [`DP_E_LANES-1:0]   positive_inf_sources;
  wire [`DP_E_LANES-1:0]   negative_inf_sources;
  wire [`DP_E_LANES-1:0]   included_negative;
  wire [`DP_SPECIAL_W-1:0] special_d;
  wire                     all_negative_d;

  genvar element_index;
  generate
    for (element_index = 0; element_index < `DP_E_LANES; element_index = element_index + 1) begin : g_pair
      localparam integer H_SLOT = (element_index % `DP_LANES) * `DP_UNPACK_ATOM_SIGN_W;
      localparam integer Q_SLOT = ((element_index / `DP_UNPACK_ATOM_Q_LANES) % `DP_LANES) *
                                  `DP_UNPACK_ATOM_SIGN_W + (element_index % `DP_UNPACK_ATOM_Q_LANES);
      localparam integer E_SLOT = element_index;
      localparam integer H_SIG  = (element_index % `DP_LANES) * `DP_UNPACK_ATOM_Q_LANES;
      localparam integer Q_SIG  = element_index % `DP_Q_LANES;

      wire                       element_used;
      wire [`DP_NUM_CLASS_W-1:0] a_class;
      wire [`DP_NUM_CLASS_W-1:0] b_class;
      wire                       a_sign;
      wire                       b_sign;
      wire                       a_signaling;
      wire                       b_signaling;
      wire                       pair_nan;
      wire                       pair_inf;
      wire                       pair_zero;
      wire                       pair_infinity;

      // Active element mask per format: TF32=1, FP16/BF16=2, Q/INT8=4, E=8
      assign element_used = (element_index == 0) ? 1'b1 :
                            (element_index == 1) ? ~s0_is_tf32 :
                            (element_index <  4) ? ~s0_is_th :
                                                   s0_is_e;

      assign a_class      = s0_is_th ? a_classes_d[H_SLOT*`DP_NUM_CLASS_W+:`DP_NUM_CLASS_W] :
                            s0_is_e  ? a_classes_d[E_SLOT*`DP_NUM_CLASS_W+:`DP_NUM_CLASS_W] :
                                       a_classes_d[Q_SLOT*`DP_NUM_CLASS_W+:`DP_NUM_CLASS_W];
      assign b_class      = s0_is_th ? b_classes_d[H_SLOT*`DP_NUM_CLASS_W+:`DP_NUM_CLASS_W] :
                            s0_is_e  ? b_classes_d[E_SLOT*`DP_NUM_CLASS_W+:`DP_NUM_CLASS_W] :
                                       b_classes_d[Q_SLOT*`DP_NUM_CLASS_W+:`DP_NUM_CLASS_W];
      assign a_sign       = s0_is_th ? a_signs_d[H_SLOT] :
                            s0_is_e  ? a_signs_d[E_SLOT] :
                                       a_signs_d[Q_SLOT];
      assign b_sign       = s0_is_th ? b_signs_d[H_SLOT] :
                            s0_is_e  ? b_signs_d[E_SLOT] :
                                       b_signs_d[Q_SLOT];
      assign a_signaling  = s0_is_th ? a_signaling_d[H_SIG] :
                            s0_is_e  ? 1'b0 :
                                       a_signaling_d[Q_SIG];
      assign b_signaling  = s0_is_th ? b_signaling_d[H_SIG] :
                            s0_is_e  ? 1'b0 :
                                       b_signaling_d[Q_SIG];

      assign pair_nan                            = (a_class == `DP_CLASS_NAN)  | (b_class == `DP_CLASS_NAN);
      assign pair_inf                            = (a_class == `DP_CLASS_INF)  | (b_class == `DP_CLASS_INF);
      assign pair_zero                           = (a_class == `DP_CLASS_ZERO) | (b_class == `DP_CLASS_ZERO);
      assign pair_infinity                       = element_used & pair_inf & ~pair_zero & ~pair_nan;
      assign product_negative_d[element_index]   = element_used & (a_sign ^ b_sign);
      if (element_index < `DP_Q_LANES) begin : g_active
        assign product_active_d[element_index]   = element_used &
                                                   (a_class == `DP_CLASS_FINITE) &
                                                   (b_class == `DP_CLASS_FINITE);
      end
      assign nan_sources[element_index]          = element_used & pair_nan;
      assign invalid_sources[element_index]      = element_used & (a_signaling | b_signaling | (pair_inf & pair_zero));
      assign positive_inf_sources[element_index] = pair_infinity & ~product_negative_d[element_index];
      assign negative_inf_sources[element_index] = pair_infinity & product_negative_d[element_index];
      assign included_negative[element_index]    = ~element_used | product_negative_d[element_index];
    end
  endgenerate

  assign special_d[`DP_SP_NAN]     = |nan_sources;
  assign special_d[`DP_SP_POS_INF] = |positive_inf_sources;
  assign special_d[`DP_SP_NEG_INF] = |negative_inf_sources;
  assign special_d[`DP_SP_INVALID] = (|invalid_sources) | ((|positive_inf_sources) & (|negative_inf_sources));
  assign all_negative_d            = &included_negative;

  // 4. Unified Stage 1 register boundary (same-enable A/B slices and sidebands bundled into shared DFFEs)
  wire s0_base_en;
  assign s0_base_en = rst_n & in_valid;

  generate
    for (atom_index = 0; atom_index < `DP_LANES; atom_index = atom_index + 1) begin : g_s1_atom_reg
      wire [`DP_HALF_W-1:0]            r1_a_mantissa;
      wire [`DP_HALF_W-1:0]            r1_b_mantissa;
      wire [`DP_UNPACK_ATOM_EXP_W-1:0] r1_a_exponent;
      wire [`DP_UNPACK_ATOM_EXP_W-1:0] r1_b_exponent;

      if (PRECISION_GATING != 0) begin : g_gated
        wire s0_atom_active;
        wire s1_atom_active;

        assign s0_atom_active = (atom_index == 0) ? 1'b1 : ~s0_is_tf32;
        assign s1_atom_active = (atom_index == 0) ? 1'b1 : ~s1_is_tf32;

        // Mantissa gating: QE merges [15:8] into one E-only bank; All splits [7:0], [10:8], [15:11]
        if (QE_ONLY != 0) begin : g_qe_mant
          wire [7:0] r1_a_mant_low8;
          wire [7:0] r1_b_mant_low8;
          wire [7:0] r1_a_mant_hi8;
          wire [7:0] r1_b_mant_hi8;

          dp_lib_DFFE #(.WIDTH(16))
          ff_s0_s1_mant_low8 (.clock(clock), .in_en(s0_base_en), .in_d({a_mantissas_d[atom_index][7:0], b_mantissas_d[atom_index][7:0]}), .out_q({r1_a_mant_low8, r1_b_mant_low8}));
          dp_lib_DFFE #(.WIDTH(16))
          ff_s0_s1_mant_hi8 (.clock(clock), .in_en(s0_base_en & s0_is_e), .in_d({a_mantissas_d[atom_index][15:8], b_mantissas_d[atom_index][15:8]}), .out_q({r1_a_mant_hi8, r1_b_mant_hi8}));

          assign r1_a_mantissa = {(s1_is_e ? r1_a_mant_hi8 : 8'd0), r1_a_mant_low8};
          assign r1_b_mantissa = {(s1_is_e ? r1_b_mant_hi8 : 8'd0), r1_b_mant_low8};
        end else begin : g_all_mant
          wire [7:0] r1_a_mant_low8;
          wire [7:0] r1_b_mant_low8;
          wire [2:0] r1_a_mant_mid3;
          wire [2:0] r1_b_mant_mid3;
          wire [4:0] r1_a_mant_hi5;
          wire [4:0] r1_b_mant_hi5;

          dp_lib_DFFE #(.WIDTH(16))
          ff_s0_s1_mant_low8 (.clock(clock), .in_en(s0_base_en & s0_atom_active), .in_d({a_mantissas_d[atom_index][7:0], b_mantissas_d[atom_index][7:0]}), .out_q({r1_a_mant_low8, r1_b_mant_low8}));
          dp_lib_DFFE #(.WIDTH(6))
          ff_s0_s1_mant_mid3 (.clock(clock), .in_en(s0_base_en & s0_atom_active & s0_need_mant_mid3), .in_d({a_mantissas_d[atom_index][10:8], b_mantissas_d[atom_index][10:8]}), .out_q({r1_a_mant_mid3, r1_b_mant_mid3}));
          dp_lib_DFFE #(.WIDTH(10))
          ff_s0_s1_mant_hi5 (.clock(clock), .in_en(s0_base_en & s0_atom_active & s0_need_mant_hi5), .in_d({a_mantissas_d[atom_index][15:11], b_mantissas_d[atom_index][15:11]}), .out_q({r1_a_mant_hi5, r1_b_mant_hi5}));

          assign r1_a_mantissa = {
            (s1_atom_active & s1_need_mant_hi5)  ? r1_a_mant_hi5  : 5'd0,
            (s1_atom_active & s1_need_mant_mid3) ? r1_a_mant_mid3 : 3'd0,
            s1_atom_active                       ? r1_a_mant_low8 : 8'd0
          };
          assign r1_b_mantissa = {
            (s1_atom_active & s1_need_mant_hi5)  ? r1_b_mant_hi5  : 5'd0,
            (s1_atom_active & s1_need_mant_mid3) ? r1_b_mant_mid3 : 3'd0,
            s1_atom_active                       ? r1_b_mant_low8 : 8'd0
          };
        end

        // Exponent gating: disable INT8, E (except atom 0 HiF4 e2 bit 0), and TF32 atom 1
        if (atom_index == 0) begin : g_exp_atom0
          wire                             r1_a_exp_low;
          wire                             r1_b_exp_low;
          wire [`DP_UNPACK_ATOM_EXP_W-2:0] r1_a_exp_upper;
          wire [`DP_UNPACK_ATOM_EXP_W-2:0] r1_b_exp_upper;

          dp_lib_DFFE #(.WIDTH(2))
          ff_s0_s1_exp_low (.clock(clock), .in_en(s0_base_en & ~s0_is_int8 & (~s0_is_e | s0_is_hif4)), .in_d({a_exponents_d[0][0], b_exponents_d[0][0]}), .out_q({r1_a_exp_low, r1_b_exp_low}));
          dp_lib_DFFE #(.WIDTH(2 * (`DP_UNPACK_ATOM_EXP_W - 1)))
          ff_s0_s1_exp_upper (.clock(clock), .in_en(s0_base_en & ~s0_is_int8 & ~s0_is_e), .in_d({a_exponents_d[0][`DP_UNPACK_ATOM_EXP_W-1:1], b_exponents_d[0][`DP_UNPACK_ATOM_EXP_W-1:1]}), .out_q({r1_a_exp_upper, r1_b_exp_upper}));

          assign r1_a_exponent = (s1_is_int8 | s1_is_e) ?
            {{(`DP_UNPACK_ATOM_EXP_W - 1){1'b0}}, (s1_is_hif4 & r1_a_exp_low)} :
            {r1_a_exp_upper, r1_a_exp_low};
          assign r1_b_exponent = (s1_is_int8 | s1_is_e) ?
            {{(`DP_UNPACK_ATOM_EXP_W - 1){1'b0}}, (s1_is_hif4 & r1_b_exp_low)} :
            {r1_b_exp_upper, r1_b_exp_low};
        end else begin : g_exp_atom1
          wire [`DP_UNPACK_ATOM_EXP_W-1:0] r1_a_exp_raw;
          wire [`DP_UNPACK_ATOM_EXP_W-1:0] r1_b_exp_raw;

          dp_lib_DFFE #(.WIDTH(2 * `DP_UNPACK_ATOM_EXP_W))
          ff_s0_s1_exp_all (.clock(clock), .in_en(s0_base_en & ~s0_is_tf32 & ~s0_is_int8 & ~s0_is_e), .in_d({a_exponents_d[1], b_exponents_d[1]}), .out_q({r1_a_exp_raw, r1_b_exp_raw}));

          assign r1_a_exponent = (s1_is_tf32 | s1_is_int8 | s1_is_e) ? {`DP_UNPACK_ATOM_EXP_W{1'b0}} : r1_a_exp_raw;
          assign r1_b_exponent = (s1_is_tf32 | s1_is_int8 | s1_is_e) ? {`DP_UNPACK_ATOM_EXP_W{1'b0}} : r1_b_exp_raw;
        end
      end else begin : g_ungated
        dp_lib_DFFE #(.WIDTH(2 * `DP_HALF_W))
        ff_s0_s1_mantissas (.clock(clock), .in_en(s0_base_en), .in_d({a_mantissas_d[atom_index], b_mantissas_d[atom_index]}), .out_q({r1_a_mantissa, r1_b_mantissa}));
        dp_lib_DFFE #(.WIDTH(2 * `DP_UNPACK_ATOM_EXP_W))
        ff_s0_s1_exponents (.clock(clock), .in_en(s0_base_en), .in_d({a_exponents_d[atom_index], b_exponents_d[atom_index]}), .out_q({r1_a_exponent, r1_b_exponent}));
      end

      assign out_a_mantissas[atom_index*`DP_HALF_W+:`DP_HALF_W]                       = r1_a_mantissa;
      assign out_b_mantissas[atom_index*`DP_HALF_W+:`DP_HALF_W]                       = r1_b_mantissa;
      assign out_a_exponents[atom_index*`DP_UNPACK_ATOM_EXP_W+:`DP_UNPACK_ATOM_EXP_W] = r1_a_exponent;
      assign out_b_exponents[atom_index*`DP_UNPACK_ATOM_EXP_W+:`DP_UNPACK_ATOM_EXP_W] = r1_b_exponent;
    end
  endgenerate

  // Paired sideband registers (13-bit bundled sign/active/all_negative + 4-bit gated special)
  dp_lib_DFFE #(.WIDTH(`DP_E_LANES + `DP_Q_LANES + 1))
  ff_s0_s1_pair_flags (.clock(clock), .in_en(s0_base_en), .in_d({product_negative_d, product_active_d, all_negative_d}), .out_q({out_product_negative, out_product_active, out_all_negative}));

  generate
    if (PRECISION_GATING != 0) begin : g_gated_special
      wire [`DP_SPECIAL_W-1:0] r1_special_raw;

      dp_lib_DFFE #(.WIDTH(`DP_SPECIAL_W))
      ff_s0_s1_special (.clock(clock), .in_en(s0_base_en & s0_has_special), .in_d(special_d), .out_q(r1_special_raw));
      assign out_special = s1_has_special ? r1_special_raw : {`DP_SPECIAL_W{1'b0}};
    end else begin : g_full_special
      dp_lib_DFFE #(.WIDTH(`DP_SPECIAL_W))
      ff_s0_s1_special (.clock(clock), .in_en(s0_base_en), .in_d(special_d), .out_q(out_special));
    end
  endgenerate

endmodule
