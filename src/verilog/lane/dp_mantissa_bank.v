`include "dp_defs.vh"

// Stage 2 combinational lane multiplier bank: two reusable dp_mul_unit sets (108b compact output).
// Eliminates dead upper bits on slots 2..7 and minimizes output routing to 32b of 2-to-1 muxes
// (slot 0, slot 1[21:16], slot 2/3[15:8], and slots 4..7 route directly with 0 muxes).
//
// Unsigned mantissa operands A/B -> product Y (sign travels separately):
// Precision     | A/B S | A/B I | A/B F | Y S | Y I | Y F
// ------------- | ----- | ----- | ----- | --- | --- | ---
// TF32 / FP16   | 0     | 1     | 10    | 0   | 2   | 20
// BF16          | 0     | 1     | 7     | 0   | 2   | 14
// MXFP8 / MXFP6 | 0     | 1     | 3     | 0   | 2   | 6
// MXFP4 / NVFP4 | 0     | 3     | 1     | 0   | 6   | 2
// HiF4          | 0     | 2     | 2     | 0   | 4   | 4
// INT8          | 0     | 8     | 0     | 0   | 16  | 0
module dp_mantissa_bank (
  input  wire [`DP_TYPE_W-1:0]         in_datatype,
  input  wire                          in_enable,
  input  wire [`DP_UNPACK_MANT_W-1:0]  in_a_mantissas,
  input  wire [`DP_UNPACK_MANT_W-1:0]  in_b_mantissas,

  // Compact zero-waste logical product slots (2x22b + 2x15b + 4x8b = 106b)
  output wire [`DP_PRODUCT_W-1:0]      out_p0,
  output wire [`DP_PRODUCT_W-1:0]      out_p1,
  output wire [`DP_INT_PRODUCT_W-2:0]  out_p2,
  output wire [`DP_INT_PRODUCT_W-2:0]  out_p3,
  output wire [4*2*`DP_MUL_LO-1:0]     out_e_hi
);

  // 1. Single-copy format family decoding shared across both multiplier units
  wire is_tf32;
  wire is_fp16;
  wire is_bf16;
  wire is_h;
  wire is_int8;
  wire is_e;
  wire is_q;

  assign is_tf32 = (in_datatype == `DP_DT_TF32);
  assign is_fp16 = (in_datatype == `DP_DT_FP16);
  assign is_bf16 = (in_datatype == `DP_DT_BF16);
  assign is_h    = is_fp16 | is_bf16;
  assign is_int8 = (in_datatype == `DP_DT_INT8);
  assign is_e    = (in_datatype == `DP_DT_MXFP4) |
                   (in_datatype == `DP_DT_NVFP4) |
                   (in_datatype == `DP_DT_HIF4);
  assign is_q    = (in_datatype == `DP_DT_MX8_E4M3) |
                   (in_datatype == `DP_DT_MX8_E5M2) |
                   (in_datatype == `DP_DT_MX6_E3M2) |
                   (in_datatype == `DP_DT_MX6_E2M3);

  // 2. Two reusable quad-multiplier units (bank 0 handles atom 0 & TF32; bank 1 handles atom 1)
  wire [`DP_PRODUCT_W-1:0]     b0_p0;
  wire [`DP_INT_PRODUCT_W-2:0] b0_p1;
  wire [2*`DP_MUL_LO-1:0]      b0_p2;
  wire [2*`DP_MUL_LO-1:0]      b0_p3;

  wire [`DP_PRODUCT_W-1:0]     b1_p0;
  wire [`DP_INT_PRODUCT_W-2:0] b1_p1;
  wire [2*`DP_MUL_LO-1:0]      b1_p2;
  wire [2*`DP_MUL_LO-1:0]      b1_p3;

  dp_mul_unit u_mul_bank_0 (
    .in_en_th   (in_enable & (is_tf32 | is_fp16)),
    .in_en_bf16 (in_enable & is_bf16),
    .in_en_int8 (in_enable & is_int8),
    .in_en_q    (in_enable & is_q),
    .in_en_e    (in_enable & is_e),
    .in_a_atom  (in_a_mantissas[0+:`DP_HALF_W]),
    .in_b_atom  (in_b_mantissas[0+:`DP_HALF_W]),
    .out_p0     (b0_p0),
    .out_p1     (b0_p1),
    .out_p2     (b0_p2),
    .out_p3     (b0_p3)
  );

  dp_mul_unit u_mul_bank_1 (
    .in_en_th   (in_enable & is_fp16),
    .in_en_bf16 (in_enable & is_bf16),
    .in_en_int8 (in_enable & is_int8),
    .in_en_q    (in_enable & is_q),
    .in_en_e    (in_enable & is_e),
    .in_a_atom  (in_a_mantissas[`DP_HALF_W+:`DP_HALF_W]),
    .in_b_atom  (in_b_mantissas[`DP_HALF_W+:`DP_HALF_W]),
    .out_p0     (b1_p0),
    .out_p1     (b1_p1),
    .out_p2     (b1_p2),
    .out_p3     (b1_p3)
  );

  // 3. Minimal-mux routing to logical slots 0..7 (only 31 bits need a 2-to-1 mux)
  assign out_p0   = b0_p0;
  assign out_p1   = {
    b1_p0[21:16],
    is_int8 ? {1'b0, b0_p1[14:8]} : b1_p0[15:8],
    is_h    ? b1_p0[7:0]          : b0_p1[7:0]
  };
  assign out_p2   = {b1_p0[14:8], (is_e ? b0_p2 : b1_p0[7:0])};
  assign out_p3   = {b1_p1[14:8], (is_e ? b0_p3 : b1_p1[7:0])};
  assign out_e_hi = {b1_p3, b1_p2, b1_p1[7:0], b1_p0[7:0]};

endmodule
