`include "dp_defs.vh"

// Stage 2 combinational QE product and exponent bank (v2.0):
// - Eight unsigned 4x4 multipliers: Q activates slots 0..3 only; E activates all 8 slots.
// - Four U5+U5=U6 Q exponent adders (eliminating 4 dead E-slot adders) gated off in E mode.
// - Single 2-gate half-adder for HiF4 shared e2 sum (gated to HiF4 only).
// Precision | operand S I F | product S I F
// --------- | ------------- | -------------
// Q         | 0 1 3         | 0 2 6
// MX / NV   | 0 3 1         | 0 6 2
// HiF4      | 0 2 2         | 0 4 4
module dp_qe_product_bank (
  input  wire [                   `DP_TYPE_W-1:0] in_datatype,
  input  wire                                     in_enable,
  input  wire [            `DP_UNPACK_MANT_W-1:0] in_a_mantissas,
  input  wire [            `DP_UNPACK_MANT_W-1:0] in_b_mantissas,
  input  wire [             `DP_UNPACK_EXP_W-1:0] in_a_exponents,
  input  wire [             `DP_UNPACK_EXP_W-1:0] in_b_exponents,
  output wire [  `DP_E_LANES*2*`DP_EIGHTH_W-1:0]  out_products,
  output wire [`DP_Q_LANES*(`DP_Q_EXP_W+1)-1:0]   out_q_exponents,
  output wire [                 `DP_E_GUARD-1:0]  out_hif4_e2_sum
);

  wire select_e;
  wire select_hif4;
  wire q_exp_en;

  assign select_e    = (in_datatype >= `DP_DT_MXFP4) & (in_datatype <= `DP_DT_HIF4);
  assign select_hif4 = (in_datatype == `DP_DT_HIF4);
  assign q_exp_en    = in_enable & ~select_e;

  // 1. Eight 4x4 unsigned multipliers (slots 4..7 isolated in Q mode)
  genvar element_index;
  generate
    for (element_index = 0; element_index < `DP_E_LANES; element_index = element_index + 1) begin : g_product
      localparam integer Q_INDEX       = element_index % `DP_Q_LANES;
      localparam integer Q_MANT_OFFSET = (Q_INDEX / `DP_UNPACK_ATOM_Q_LANES) * `DP_HALF_W +
                                         (Q_INDEX % `DP_UNPACK_ATOM_Q_LANES) * `DP_EIGHTH_W;

      wire                    slot_enabled;
      wire [`DP_EIGHTH_W-1:0] a_magnitude;
      wire [`DP_EIGHTH_W-1:0] b_magnitude;

      assign slot_enabled = in_enable & (select_e | (element_index < `DP_Q_LANES));
      assign a_magnitude  = ~slot_enabled ? {`DP_EIGHTH_W{1'b0}} :
                            select_e      ? in_a_mantissas[element_index*`DP_EIGHTH_W+:`DP_EIGHTH_W] :
                                            in_a_mantissas[Q_MANT_OFFSET+:`DP_EIGHTH_W];
      assign b_magnitude  = ~slot_enabled ? {`DP_EIGHTH_W{1'b0}} :
                            select_e      ? in_b_mantissas[element_index*`DP_EIGHTH_W+:`DP_EIGHTH_W] :
                                            in_b_mantissas[Q_MANT_OFFSET+:`DP_EIGHTH_W];

      dp_mul_unsigned #(
        .A_W (`DP_EIGHTH_W),
        .B_W (`DP_EIGHTH_W)
      ) u_mantissa_multiply (
        .in_a        (a_magnitude),
        .in_b        (b_magnitude),
        .out_product (out_products[element_index*2*`DP_EIGHTH_W+:2*`DP_EIGHTH_W])
      );
    end
  endgenerate

  // 2. Four U5+U5=U6 exponent adders exclusively for Q slots 0..3 (isolated in E mode)
  generate
    for (element_index = 0; element_index < `DP_Q_LANES; element_index = element_index + 1) begin : g_q_exponent
      localparam integer Q_EXP_OFFSET = (element_index / `DP_UNPACK_ATOM_Q_LANES) * `DP_UNPACK_ATOM_EXP_W +
                                        (element_index % `DP_UNPACK_ATOM_Q_LANES) * `DP_Q_EXP_W;

      wire [`DP_Q_EXP_W-1:0] a_exponent;
      wire [`DP_Q_EXP_W-1:0] b_exponent;

      assign a_exponent = q_exp_en ? in_a_exponents[Q_EXP_OFFSET+:`DP_Q_EXP_W] : {`DP_Q_EXP_W{1'b0}};
      assign b_exponent = q_exp_en ? in_b_exponents[Q_EXP_OFFSET+:`DP_Q_EXP_W] : {`DP_Q_EXP_W{1'b0}};
      assign out_q_exponents[element_index*(`DP_Q_EXP_W+1)+:`DP_Q_EXP_W+1] = {1'b0, a_exponent} + {1'b0, b_exponent};
    end
  endgenerate

  // 3. Single 2-gate half-adder for HiF4 shared e2 exponent sum (0..2)
  assign out_hif4_e2_sum = (in_enable & select_hif4) ?
                           ({1'b0, in_a_exponents[0]} + {1'b0, in_b_exponents[0]}) :
                           {`DP_E_GUARD{1'b0}};

endmodule
