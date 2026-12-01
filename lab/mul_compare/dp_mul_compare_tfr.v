`include "dp_defs.vh"

// Combinational T1H2Q4E8/INT8 lane probe with the pinned TFR ASIC multiplier leaves.
// Format banks compute independently and result selection exposes unscaled products.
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
  wire        mx_enabled;
  wire        nv_enabled;
  wire        int_enabled;

  assign is_tf32      = (in_datatype == `DP_DT_TF32);
  assign is_bf16      = (in_datatype == `DP_DT_BF16);
  assign wide_enabled = in_enable & (is_tf32 | is_bf16 | (in_datatype == `DP_DT_FP16));
  assign q_enabled    = in_enable & ((in_datatype == `DP_DT_MX8_E4M3) |
                                      (in_datatype == `DP_DT_MX8_E5M2));
  assign mx_enabled   = in_enable & (in_datatype == `DP_DT_MXFP4);
  assign nv_enabled   = in_enable & (in_datatype == `DP_DT_NVFP4);
  assign int_enabled  = in_enable & (in_datatype == `DP_DT_INT8);

  wire [`DP_PRODUCT_W-1:0]     wide_products [0:1];
  wire [2*`DP_MUL_LO*`DP_Q_LANES-1:0] q_products_raw;
  wire [2*`DP_MUL_LO*`DP_Q_LANES-1:0] q_products;
  wire [2*`DP_UNPACK_MANT_W-1:0] mxfp4_products;
  wire [2*`DP_UNPACK_MANT_W-1:0] nvfp4_products;
  wire [2*`DP_UNPACK_MANT_W-1:0] fp4_products;
  wire [`DP_INT_PRODUCT_W-1:0] int_products [0:`DP_Q_LANES-1];

  genvar element_index;
  generate
    for (element_index = 0; element_index < `DP_LANES; element_index = element_index + 1) begin : g_wide
      localparam integer OFFSET = element_index * `DP_HALF_W;

      wire                  lane_selected;
      wire [`DP_MANT_W-1:0] a_significand;
      wire [`DP_MANT_W-1:0] b_significand;
      wire [`DP_PRODUCT_W-1:0] product_raw;

      // TFR folds BF16 into the same I1F10 input as TF32 and FP16. Restore I2F14 at the interface.
      assign lane_selected = wide_enabled & ((element_index == 0) | ~is_tf32);
      assign a_significand = ((element_index != 0) & is_tf32) ? {`DP_MANT_W{1'b0}} :
                             is_bf16 ? {in_a_payload[OFFSET+:8], 3'd0} :
                                       in_a_payload[OFFSET+:`DP_MANT_W];
      assign b_significand = ((element_index != 0) & is_tf32) ? {`DP_MANT_W{1'b0}} :
                             is_bf16 ? {in_b_payload[OFFSET+:8], 3'd0} :
                                       in_b_payload[OFFSET+:`DP_MANT_W];
      assign wide_products[element_index] = ~lane_selected ? {`DP_PRODUCT_W{1'b0}} :
                                             is_bf16 ? {6'd0, product_raw[21:6]} : product_raw;

      VX_tcu_tfr_wmul #(
        .N       (`DP_MANT_W),
        .USE_DSP (0),
        .OUT_REG (0)
      ) u_mul (
        .clk    (1'b0),
        .enable (1'b1),
        .a      (a_significand),
        .b      (b_significand),
        .p      (product_raw)
      );
    end

    for (element_index = 0; element_index < `DP_LANES; element_index = element_index + 1) begin : g_q
      localparam integer INPUT_OFFSET = element_index * `DP_HALF_W;
      localparam integer OUTPUT_OFFSET = element_index * 4 * `DP_MUL_LO;

      VX_tcu_tfr_wmul #(
        .N       (`DP_MUL_LO),
        .LANES   (2),
        .USE_DSP (0),
        .OUT_REG (0)
      ) u_mul (
        .clk    (1'b0),
        .enable (1'b1),
        .a      (in_a_payload[INPUT_OFFSET+:2*`DP_MUL_LO]),
        .b      (in_b_payload[INPUT_OFFSET+:2*`DP_MUL_LO]),
        .p      (q_products_raw[OUTPUT_OFFSET+:4*`DP_MUL_LO])
      );
    end

    for (element_index = 0; element_index < `DP_Q_LANES; element_index = element_index + 1) begin : g_int8
      localparam integer OFFSET = element_index * `DP_QUARTER_W;
      wire signed [`DP_QUARTER_W:0] a_signed;
      wire signed [`DP_QUARTER_W:0] b_signed;
      wire signed [`DP_INT_PRODUCT_W:0] product_signed;

      // Signed case of VX_tcu_tfr_mul_int.g_lut.g_i8; the requested interface has only signed INT8.
      assign a_signed = $signed({in_a_payload[OFFSET+7], in_a_payload[OFFSET+:`DP_QUARTER_W]});
      assign b_signed = $signed({in_b_payload[OFFSET+7], in_b_payload[OFFSET+:`DP_QUARTER_W]});
      assign product_signed = a_signed * b_signed;
      assign int_products[element_index] = int_enabled ? product_signed[15:0] : 16'd0;
    end
  endgenerate

  dp_mul_compare_tfr_fp4 u_mxfp4 (
    .in_a_payload (in_a_payload),
    .in_b_payload (in_b_payload),
    .out_products (mxfp4_products)
  );

  dp_mul_compare_tfr_fp4 u_nvfp4 (
    .in_a_payload (in_a_payload),
    .in_b_payload (in_b_payload),
    .out_products (nvfp4_products)
  );

  // Select results at the family boundary, after the native multiplier banks.
  assign q_products   = q_enabled ? q_products_raw : 32'd0;
  assign fp4_products = (mx_enabled ? mxfp4_products : 64'd0) |
                        (nv_enabled ? nvfp4_products : 64'd0);
  assign out_p0 = wide_products[0] | {6'd0, int_products[0]} | {14'd0, (q_products[7:0]   | fp4_products[7:0])};
  assign out_p1 = wide_products[1] | {6'd0, int_products[1]} | {14'd0, (q_products[15:8]  | fp4_products[15:8])};
  assign out_p2 = int_products[2] | {8'd0, (q_products[23:16] | fp4_products[23:16])};
  assign out_p3 = int_products[3] | {8'd0, (q_products[31:24] | fp4_products[31:24])};
  assign out_e_hi = fp4_products[63:32];

endmodule
