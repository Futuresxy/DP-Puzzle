`include "dp_defs.vh"

// Pure combinational half-lane T/H/INT8 decoder (ATOM_INDEX = 0 or 1; TF32 uses atom 0 only).
// Used exclusively by full-precision dp_lane_unpack (statically omitted when QE_ONLY = 1).
// Magnitude layout: TF32/FP16 = I1F10, BF16 = I1F7, INT8 = 2x I8F0 (sign shared with Q byte MSB).
module dp_decode_th_int #(
  parameter integer ATOM_INDEX = 0
) (
  input  wire [`DP_LANE_W-1:0]             in_data,
  input  wire [`DP_TYPE_W-1:0]             in_datatype,
  output wire [`DP_HALF_W-1:0]             out_th_mantissa,
  output wire [`DP_UNPACK_ATOM_EXP_W-1:0]  out_th_exponent,
  output wire [`DP_UNPACK_ATOM_SIGN_W-1:0] out_th_sign,
  output wire [`DP_UNPACK_ATOM_CLASS_W-1:0] out_th_class,
  output wire [`DP_HALF_W-1:0]             out_int_mantissa,
  output wire [`DP_UNPACK_ATOM_CLASS_W-1:0] out_int_class
);

  localparam integer H_LSB = ATOM_INDEX * `DP_HALF_W;

  wire is_tf32;
  wire is_bf16;

  assign is_tf32 = (ATOM_INDEX == 0) & (in_datatype == `DP_DT_TF32);
  assign is_bf16 = (in_datatype == `DP_DT_BF16);

  // 1. T/H family decode (1 element per half-lane)
  wire [`DP_EXP_W-1:0]  th_exp_raw;
  wire [`DP_FP16_F-1:0] th_frac_raw;
  wire                  th_exp_nz;
  wire                  th_exp_ones;
  wire                  th_frac_nz;
  wire                  th_is_nan;
  wire                  th_is_inf;
  wire                  th_is_zero;
  wire [`DP_EXP_W-1:0]  th_eff_exp;
  wire [`DP_MANT_W-1:0] th_eff_mant;

  wire is_fp16;
  wire [`DP_FP32_E-1:0] tf32_exponent;
  wire [`DP_BF16_E-1:0] bf16_exponent;
  wire [`DP_FP16_E-1:0] fp16_exponent;
  wire [`DP_FP16_F-1:0] tf32_fraction;
  wire [`DP_BF16_F-1:0] bf16_fraction;
  wire [`DP_FP16_F-1:0] fp16_fraction;

  assign is_fp16       = ~(is_tf32 | is_bf16);
  assign tf32_exponent = in_data[`DP_TF32_PAD+`DP_FP16_F+:`DP_FP32_E];
  assign bf16_exponent = in_data[H_LSB+`DP_BF16_F+:`DP_BF16_E];
  assign fp16_exponent = in_data[H_LSB+`DP_FP16_F+:`DP_FP16_E];
  assign tf32_fraction = in_data[`DP_TF32_PAD+:`DP_FP16_F];
  assign bf16_fraction = in_data[H_LSB+:`DP_BF16_F];
  assign fp16_fraction = in_data[H_LSB+:`DP_FP16_F];

  // Decode each encoding before selecting its class so datatype never drives a field
  // mux followed by an exponent/fraction reduction.
  assign th_exp_nz   = (is_tf32 & (|tf32_exponent)) |
                       (is_bf16 & (|bf16_exponent)) |
                       (is_fp16 & (|fp16_exponent));
  assign th_exp_ones = (is_tf32 & (&tf32_exponent)) |
                       (is_bf16 & (&bf16_exponent)) |
                       (is_fp16 & (&fp16_exponent));
  assign th_frac_nz  = (is_tf32 & (|tf32_fraction)) |
                       (is_bf16 & (|bf16_fraction)) |
                       (is_fp16 & (|fp16_fraction));

  assign th_exp_raw  = ({`DP_EXP_W{is_tf32}} & tf32_exponent) |
                       ({`DP_EXP_W{is_bf16}} & bf16_exponent) |
                       ({`DP_EXP_W{is_fp16}} & {{(`DP_EXP_W-`DP_FP16_E){1'b0}}, fp16_exponent});
  assign th_frac_raw = ({`DP_FP16_F{is_tf32}} & tf32_fraction) |
                       ({`DP_FP16_F{is_bf16}} & {{(`DP_FP16_F-`DP_BF16_F){1'b0}}, bf16_fraction}) |
                       ({`DP_FP16_F{is_fp16}} & fp16_fraction);
  assign th_is_nan   = th_exp_ones & th_frac_nz;
  assign th_is_inf   = th_exp_ones & ~th_frac_nz;
  assign th_is_zero  = ~th_exp_nz & ~th_frac_nz;

  assign th_eff_exp  = (th_exp_ones | ~th_exp_nz) ?
                       {{(`DP_EXP_W - 1){1'b0}}, 1'b1} :
                       th_exp_raw;
  assign th_eff_mant = th_exp_ones ? {`DP_MANT_W{1'b0}} :
                       is_bf16                 ? {{(`DP_MANT_W - `DP_BF16_F - 1){1'b0}}, th_exp_nz, th_frac_raw[`DP_BF16_F-1:0]} :
                                                 {th_exp_nz, th_frac_raw};

  assign out_th_mantissa  = {{(`DP_HALF_W - `DP_MANT_W){1'b0}}, th_eff_mant};
  assign out_th_exponent  = {{(`DP_UNPACK_ATOM_EXP_W - `DP_EXP_W){1'b0}}, th_eff_exp};
  assign out_th_sign      = {{(`DP_UNPACK_ATOM_SIGN_W - 1){1'b0}},
                             (is_tf32 ? in_data[`DP_LANE_W-1] : in_data[H_LSB+`DP_HALF_W-1])};
  assign out_th_class     = {{(`DP_UNPACK_ATOM_CLASS_W - `DP_NUM_CLASS_W){1'b0}},
                             th_is_nan | th_is_inf, th_is_nan | (~th_is_inf & ~th_is_zero)};

  // 2. Signed INT8 decode (2 elements per half-lane; preserves abs(-128) = 128)
  genvar slot_index;
  generate
    for (slot_index = 0; slot_index < `DP_UNPACK_ATOM_Q_LANES; slot_index = slot_index + 1) begin : g_int_slot
      localparam integer INT_LSB = (ATOM_INDEX * `DP_UNPACK_ATOM_Q_LANES + slot_index) * `DP_QUARTER_W;

      wire [`DP_QUARTER_W-1:0] raw_int;
      assign raw_int = in_data[INT_LSB+:`DP_QUARTER_W];

      assign out_int_mantissa[slot_index*`DP_QUARTER_W+:`DP_QUARTER_W] =
        raw_int[`DP_QUARTER_W-1] ? (~raw_int + {{(`DP_QUARTER_W - 1){1'b0}}, 1'b1}) : raw_int;
      assign out_int_class[slot_index*`DP_NUM_CLASS_W+:`DP_NUM_CLASS_W] =
        (|raw_int) ? `DP_CLASS_FINITE : `DP_CLASS_ZERO;
    end
  endgenerate

  assign out_int_class[`DP_UNPACK_ATOM_CLASS_W-1:`DP_UNPACK_ATOM_Q_LANES*`DP_NUM_CLASS_W] =
    {(`DP_UNPACK_ATOM_CLASS_W - `DP_UNPACK_ATOM_Q_LANES * `DP_NUM_CLASS_W){1'b0}};

endmodule
