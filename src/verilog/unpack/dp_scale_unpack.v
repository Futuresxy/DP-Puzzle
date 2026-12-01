`include "dp_defs.vh"

// Combinational block-scale unpacker -> unsigned I1F3 magnitude and 8-bit exponent.
// Shares a single 8-bit subtractor across E8M0 (-127), E6M2 (-48), and E4M3 (-7).
// UNBIASED_EXPONENT=1 (default) outputs signed 8b unbiased exponent; 0 outputs bias=127 (legacy E64).
module dp_scale_unpack #(
  parameter integer UNBIASED_EXPONENT = 1 // 1: signed 8b unbiased exponent; 0: bias=127
) (
  input  wire [`DP_SCALE_W-1:0]      in_data,
  input  wire [`DP_SCALE_TYPE_W-1:0] in_datatype,
  output wire [`DP_SCALE_M-1:0]      out_magnitude,
  output wire [`DP_EXP_W-1:0]        out_exponent,
  output wire                        out_nan
);

  // 1. Scale format decoding and NaN detection
  wire is_e8m0;
  wire is_e6m2;
  wire is_e4m3;
  wire e4m3_exp_nz;

  assign is_e8m0     = (in_datatype == `DP_SC_E8M0);
  assign is_e6m2     = (in_datatype == `DP_SC_E6M2);
  assign is_e4m3     = (in_datatype == `DP_SC_E4M3);
  assign e4m3_exp_nz = |in_data[`DP_NV_SCALE_F+:`DP_NV_SCALE_E];

  assign out_nan     = ((is_e8m0 | is_e6m2) & (&in_data)) |
                       (is_e4m3 & (&in_data[`DP_NV_SCALE_E+`DP_NV_SCALE_F-1:0]));

  // 2. Unsigned I1F3 magnitude decode (unit 1.0 = 4'b1000 for E8M0 and SC_NONE; 0 on NaN)
  wire [`DP_SCALE_M-1:0] decoded_magnitude;

  assign decoded_magnitude = is_e6m2 ? {1'b1, in_data[`DP_HIF_SCALE_F-1:0], 1'b0} :
                             is_e4m3 ? {e4m3_exp_nz, in_data[`DP_NV_SCALE_F-1:0]} :
                                       {1'b1, {`DP_SCALE_F{1'b0}}};
  assign out_magnitude     = out_nan ? {`DP_SCALE_M{1'b0}} : decoded_magnitude;

  // 3. Single shared 8-bit unbiased exponent subtractor (E8M0: -127, E6M2: -48, E4M3: -7)
  localparam [`DP_EXP_W-1:0] BIAS_E8M0 = `DP_SCALE_BIAS;
  localparam [`DP_EXP_W-1:0] BIAS_E6M2 = `DP_HIF_SCALE_BIAS;
  localparam [`DP_EXP_W-1:0] BIAS_E4M3 = `DP_NV_SCALE_BIAS;

  wire [`DP_EXP_W-1:0] exp_raw;
  wire [`DP_EXP_W-1:0] exp_bias;
  wire [`DP_EXP_W-1:0] unbiased_exp;

  assign exp_raw      = is_e8m0 ? in_data :
                        is_e6m2 ? {{(`DP_EXP_W - `DP_HIF_SCALE_E){1'b0}}, in_data[`DP_HIF_SCALE_F+:`DP_HIF_SCALE_E]} :
                        is_e4m3 ? (e4m3_exp_nz ? {{(`DP_EXP_W - `DP_NV_SCALE_E){1'b0}}, in_data[`DP_NV_SCALE_F+:`DP_NV_SCALE_E]} : 8'd1) :
                                  8'd0;
  assign exp_bias     = is_e8m0 ? BIAS_E8M0 :
                        is_e6m2 ? BIAS_E6M2 :
                        is_e4m3 ? BIAS_E4M3 :
                                  8'd0;
  assign unbiased_exp = out_nan ? 8'd0 : (exp_raw - exp_bias);

  generate
    if (UNBIASED_EXPONENT != 0) begin : g_unbiased
      assign out_exponent = unbiased_exp;
    end else begin : g_biased
      assign out_exponent = unbiased_exp + BIAS_E8M0;
    end
  endgenerate

endmodule
