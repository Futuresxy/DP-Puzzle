`include "dp_defs.vh"

// Combinational T1H2Q4E8/INT8 lane probe using the production multiplier bank.
// The common FP4 input is an E2M1 payload. Fold its exponent into U4 I3F1 before multiplication.
module dp_mul_compare_dp (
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

  wire is_tf32;
  wire is_h;
  wire is_q;
  wire is_e;
  wire is_int8;
  wire bank_enabled;
  wire uses_p2_p3;

  assign is_tf32 = (in_datatype == `DP_DT_TF32);
  assign is_h    = (in_datatype == `DP_DT_FP16) | (in_datatype == `DP_DT_BF16);
  assign is_q    = (in_datatype == `DP_DT_MX8_E4M3) | (in_datatype == `DP_DT_MX8_E5M2);
  assign is_e    = (in_datatype == `DP_DT_MXFP4) | (in_datatype == `DP_DT_NVFP4);
  assign is_int8 = (in_datatype == `DP_DT_INT8);
  assign bank_enabled = in_enable & (is_tf32 | is_h | is_q | is_e | is_int8);
  assign uses_p2_p3   = is_q | is_e | is_int8;

  function [3:0] fold_e2m1;
    input [2:0] element_payload;
    begin
      case (element_payload)
        3'd5:    fold_e2m1 = 4'd6;
        3'd6:    fold_e2m1 = 4'd8;
        3'd7:    fold_e2m1 = 4'd12;
        default: fold_e2m1 = {1'b0, element_payload};
      endcase
    end
  endfunction

  wire [`DP_UNPACK_MANT_W-1:0] a_mantissas;
  wire [`DP_UNPACK_MANT_W-1:0] b_mantissas;
  wire [`DP_UNPACK_MANT_W-1:0] a_int_magnitudes;
  wire [`DP_UNPACK_MANT_W-1:0] b_int_magnitudes;
  wire [`DP_PRODUCT_W-1:0]     bank_p0;
  wire [`DP_PRODUCT_W-1:0]     bank_p1;
  wire [`DP_INT_PRODUCT_W-1:0] bank_p2;
  wire [`DP_INT_PRODUCT_W-1:0] bank_p3;
  wire [8*`DP_MUL_LO-1:0]      bank_e_hi;
  wire [4*`DP_INT_PRODUCT_W-1:0] int_magnitude_products;
  wire [`DP_INT_PRODUCT_W-1:0]   int_products [0:`DP_Q_LANES-1];

  // Preserve the probe's U15 magnitude boundary while connecting the full production ports.
  assign int_magnitude_products = {1'b0, bank_p3[14:0], 1'b0, bank_p2[14:0], bank_p1[15:0], bank_p0[15:0]};

  genvar element_index;
  generate
    for (element_index = 0; element_index < `DP_E_LANES; element_index = element_index + 1) begin : g_e
      localparam integer OFFSET = element_index * `DP_MUL_LO;
      assign a_mantissas[OFFSET+:`DP_MUL_LO] = is_e ?
        fold_e2m1(in_a_payload[OFFSET+:3]) : in_a_payload[OFFSET+:`DP_MUL_LO];
      assign b_mantissas[OFFSET+:`DP_MUL_LO] = is_e ?
        fold_e2m1(in_b_payload[OFFSET+:3]) : in_b_payload[OFFSET+:`DP_MUL_LO];
    end
    for (element_index = 0; element_index < `DP_Q_LANES; element_index = element_index + 1) begin : g_int8
      localparam integer INPUT_OFFSET = element_index * `DP_QUARTER_W;
      localparam integer PRODUCT_OFFSET = element_index * `DP_INT_PRODUCT_W;
      wire [`DP_QUARTER_W-1:0] a_byte;
      wire [`DP_QUARTER_W-1:0] b_byte;
      wire [`DP_INT_PRODUCT_W-1:0] magnitude;

      assign a_byte = in_a_payload[INPUT_OFFSET+:`DP_QUARTER_W];
      assign b_byte = in_b_payload[INPUT_OFFSET+:`DP_QUARTER_W];
      assign magnitude = int_magnitude_products[PRODUCT_OFFSET+:`DP_INT_PRODUCT_W];
      // The production bank consumes unsigned absolute values, including 0x80 for INT8_MIN.
      assign a_int_magnitudes[INPUT_OFFSET+:`DP_QUARTER_W] = a_byte[7] ? -a_byte : a_byte;
      assign b_int_magnitudes[INPUT_OFFSET+:`DP_QUARTER_W] = b_byte[7] ? -b_byte : b_byte;
      assign int_products[element_index] = (a_byte[7] ^ b_byte[7]) ? -magnitude : magnitude;
    end
  endgenerate

  dp_mantissa_bank u_bank (
    .in_datatype    (in_datatype),
    .in_enable      (bank_enabled),
    .in_a_mantissas (is_int8 ? a_int_magnitudes : a_mantissas),
    .in_b_mantissas (is_int8 ? b_int_magnitudes : b_mantissas),
    .out_p0         (bank_p0),
    .out_p1         (bank_p1),
    .out_p2         (bank_p2),
    .out_p3         (bank_p3),
    .out_e_hi       (bank_e_hi)
  );

  // The production consumer observes only active slots. Define zeros at the comparison boundary.
  assign out_p0   = is_int8 ? {6'd0, int_products[0]} : bank_p0;
  assign out_p1   = is_int8 ? {6'd0, int_products[1]} :
                    (is_h | uses_p2_p3) ? bank_p1 : {`DP_PRODUCT_W{1'b0}};
  assign out_p2   = is_int8 ? int_products[2] : (uses_p2_p3 ? {1'b0, bank_p2[14:0]} : {`DP_INT_PRODUCT_W{1'b0}});
  assign out_p3   = is_int8 ? int_products[3] : (uses_p2_p3 ? {1'b0, bank_p3[14:0]} : {`DP_INT_PRODUCT_W{1'b0}});
  assign out_e_hi = is_e ? bank_e_hi : {(8*`DP_MUL_LO){1'b0}};

endmodule
