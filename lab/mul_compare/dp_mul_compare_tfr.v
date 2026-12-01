`include "dp_defs.vh"

// Combinational T1H2Q4E8/INT8 lane probe with TFR-style format-family multiplier banks.
// Both probes use the same inferred multiplication primitive and expose unscaled products.
module dp_mul_compare_tfr (
  input  wire [`DP_TYPE_W-1:0]        in_datatype,
  input  wire                        in_enable,
  input  wire [`DP_UNPACK_MANT_W-1:0] in_a_payload,
  input  wire [`DP_UNPACK_MANT_W-1:0] in_b_payload,
  output wire [`DP_PRODUCT_W-1:0]     out_p0,
  output wire [`DP_PRODUCT_W-1:0]     out_p1,
  output wire [`DP_INT_PRODUCT_W-1:0] out_p2,
  output wire [`DP_INT_PRODUCT_W-1:0] out_p3,
  output wire [8*`DP_MUL_LO-1:0]     out_e_hi
);

  wire        is_tf32;
  wire        is_bf16;
  wire        wide_enabled;
  wire        q_enabled;
  wire        e_enabled;
  wire        int_enabled;

  assign is_tf32      = (in_datatype == `DP_DT_TF32);
  assign is_bf16      = (in_datatype == `DP_DT_BF16);
  assign wide_enabled = in_enable & (is_tf32 | is_bf16 | (in_datatype == `DP_DT_FP16));
  assign q_enabled    = in_enable & ((in_datatype == `DP_DT_MX8_E4M3) |
                                      (in_datatype == `DP_DT_MX8_E5M2));
  assign e_enabled    = in_enable & ((in_datatype == `DP_DT_MXFP4) |
                                      (in_datatype == `DP_DT_NVFP4));
  assign int_enabled  = in_enable & (in_datatype == `DP_DT_INT8);

  wire [`DP_PRODUCT_W-1:0]     wide_products [0:1];
  wire [2*`DP_MUL_LO-1:0]      q_products [0:`DP_Q_LANES-1];
  wire [2*`DP_MUL_LO-1:0]      e_products [0:`DP_E_LANES-1];
  wire [`DP_INT_PRODUCT_W-1:0] int_products [0:`DP_Q_LANES-1];

  genvar element_index;
  generate
    for (element_index = 0; element_index < `DP_LANES; element_index = element_index + 1) begin : g_wide
      localparam integer OFFSET = element_index * `DP_HALF_W;

      wire                 active;
      wire [`DP_MANT_W-1:0] a_significand;
      wire [`DP_MANT_W-1:0] b_significand;
      wire [`DP_PRODUCT_W-1:0] product_raw;

      // TFR folds BF16 into the same I1F10 input as TF32 and FP16. Restore I2F14 at the interface.
      assign active = wide_enabled & ((element_index == 0) | ~is_tf32);
      assign a_significand = ~active ? {`DP_MANT_W{1'b0}} :
                             is_bf16 ? {in_a_payload[OFFSET+:8], 3'd0} :
                                       in_a_payload[OFFSET+:`DP_MANT_W];
      assign b_significand = ~active ? {`DP_MANT_W{1'b0}} :
                             is_bf16 ? {in_b_payload[OFFSET+:8], 3'd0} :
                                       in_b_payload[OFFSET+:`DP_MANT_W];
      assign wide_products[element_index] = is_bf16 ? {6'd0, product_raw[21:6]} : product_raw;

      dp_mul_unsigned #(
        .A_W (`DP_MANT_W),
        .B_W (`DP_MANT_W)
      ) u_mul (
        .in_a        (a_significand),
        .in_b        (b_significand),
        .out_product (product_raw)
      );
    end

    for (element_index = 0; element_index < `DP_Q_LANES; element_index = element_index + 1) begin : g_q_int
      localparam integer Q_OFFSET = (element_index / 2) * `DP_HALF_W + (element_index % 2) * `DP_MUL_LO;
      localparam integer INT_OFFSET = element_index * `DP_QUARTER_W;

      dp_mul_unsigned #(
        .A_W (`DP_MUL_LO),
        .B_W (`DP_MUL_LO)
      ) u_q_mul (
        .in_a        (in_a_payload[Q_OFFSET+:`DP_MUL_LO] & {`DP_MUL_LO{q_enabled}}),
        .in_b        (in_b_payload[Q_OFFSET+:`DP_MUL_LO] & {`DP_MUL_LO{q_enabled}}),
        .out_product (q_products[element_index])
      );

      dp_mul_unsigned #(
        .A_W (`DP_QUARTER_W),
        .B_W (`DP_QUARTER_W)
      ) u_int_mul (
        .in_a        (in_a_payload[INT_OFFSET+:`DP_QUARTER_W] & {`DP_QUARTER_W{int_enabled}}),
        .in_b        (in_b_payload[INT_OFFSET+:`DP_QUARTER_W] & {`DP_QUARTER_W{int_enabled}}),
        .out_product (int_products[element_index])
      );
    end

    for (element_index = 0; element_index < `DP_E_LANES; element_index = element_index + 1) begin : g_e
      localparam integer OFFSET = element_index * `DP_MUL_LO;
      wire [2:0] a_element;
      wire [2:0] b_element;
      wire [1:0] a_significand;
      wire [1:0] b_significand;
      wire [1:0] a_exponent;
      wire [1:0] b_exponent;
      wire [2:0] product_exponent;
      wire [3:0] product_significand;

      // Keep the E2M1 exponent outside the 2x2 multiply, as in the TFR FP4 bank.
      assign a_element       = in_a_payload[OFFSET+:3] & {3{e_enabled}};
      assign b_element       = in_b_payload[OFFSET+:3] & {3{e_enabled}};
      assign a_significand   = {(|a_element[2:1]), a_element[0]};
      assign b_significand   = {(|b_element[2:1]), b_element[0]};
      assign a_exponent      = {a_element[2] & a_element[1], a_element[2] & ~a_element[1]};
      assign b_exponent      = {b_element[2] & b_element[1], b_element[2] & ~b_element[1]};
      assign product_exponent = {1'b0, a_exponent} + {1'b0, b_exponent};
      assign e_products[element_index] = {4'd0, product_significand} << product_exponent;

      dp_mul_unsigned #(
        .A_W (2),
        .B_W (2)
      ) u_mul (
        .in_a        (a_significand),
        .in_b        (b_significand),
        .out_product (product_significand)
      );
    end
  endgenerate

  // The enabled input banks are one-hot and inactive banks contribute zero.
  assign out_p0 = wide_products[0] | {6'd0, int_products[0]} | {14'd0, (q_products[0] | e_products[0])};
  assign out_p1 = wide_products[1] | {6'd0, int_products[1]} | {14'd0, (q_products[1] | e_products[1])};
  assign out_p2 = int_products[2] | {8'd0, (q_products[2] | e_products[2])};
  assign out_p3 = int_products[3] | {8'd0, (q_products[3] | e_products[3])};
  assign out_e_hi = {e_products[7], e_products[6], e_products[5], e_products[4]};

endmodule
