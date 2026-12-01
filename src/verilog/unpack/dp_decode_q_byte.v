`include "dp_defs.vh"

// Pure combinational single-byte Q-family decoder (MXFP8 E4M3/E5M2, MXFP6 E3M2/E2M3).
// Shared across All, QE, and Q-only unpackers; uses one 5-bit re-bias adder to unify onto bias=15.
// Output magnitude is U4 I1F3 (0 on NaN/Inf); MXFP6 occupies upper 6 bits [7:2] of the byte container.
module dp_decode_q_byte (
  input  wire [`DP_QUARTER_W-1:0]   in_byte,
  input  wire [`DP_TYPE_W-1:0]      in_datatype,
  output wire [`DP_MUL_LO-1:0]      out_magnitude,
  output wire [`DP_Q_EXP_W-1:0]     out_exponent,
  output wire                       out_sign,
  output wire [`DP_NUM_CLASS_W-1:0] out_class,
  output wire                       out_signaling
);

  // Offsets unify all Q formats onto DP_Q_BIAS = 15: E5M2(+0), E4M3(+8), E3M2(+12), E2M3(+14).
  localparam [`DP_Q_EXP_W-1:0] Q_OFF_E4M3 = `DP_Q_BIAS - `DP_MX8_E4_BIAS;
  localparam [`DP_Q_EXP_W-1:0] Q_OFF_E3M2 = `DP_Q_BIAS - `DP_MX6_E3_BIAS;
  localparam [`DP_Q_EXP_W-1:0] Q_OFF_E2M3 = `DP_Q_BIAS - `DP_MX6_E2_BIAS;

  wire                    is_mx8_e4;
  wire                    is_mx8_e5;
  wire                    is_mx6_e3;
  wire                    is_mx6_e2;
  wire [`DP_Q_EXP_W-1:0]  exp_offset;
  wire [`DP_Q_EXP_W-1:0]  exp_raw;
  wire [`DP_MX8_E4_F-1:0] frac_aligned;
  wire                    exp_nz;
  wire                    exp_ones;
  wire                    frac_nz;
  wire                    is_nan;
  wire                    is_inf;
  wire                    is_zero;

  assign is_mx8_e4  = (in_datatype == `DP_DT_MX8_E4M3);
  assign is_mx8_e5  = (in_datatype == `DP_DT_MX8_E5M2);
  assign is_mx6_e3  = (in_datatype == `DP_DT_MX6_E3M2);
  assign is_mx6_e2  = (in_datatype == `DP_DT_MX6_E2M3);

  assign exp_offset = is_mx8_e4 ? Q_OFF_E4M3 :
                      is_mx6_e3 ? Q_OFF_E3M2 :
                      is_mx6_e2 ? Q_OFF_E2M3 :
                                  {`DP_Q_EXP_W{1'b0}};

  // MXFP6 is left-aligned in [7:2]; E5M2/E3M2 fractions left-align to 3-bit UQ1.3
  assign exp_raw      = is_mx8_e5 ? in_byte[2+:5] :
                        is_mx8_e4 ? {1'b0, in_byte[3+:4]} :
                        is_mx6_e3 ? {2'b00, in_byte[4+:3]} :
                                    {3'b000, in_byte[5+:2]};
  assign frac_aligned = is_mx8_e4 ? in_byte[0+:3] :
                        is_mx8_e5 ? {in_byte[0+:2], 1'b0} :
                        is_mx6_e3 ? {in_byte[2+:2], 1'b0} :
                                    in_byte[2+:3];

  assign exp_nz   = |exp_raw;
  assign exp_ones = is_mx8_e5 ? (&in_byte[2+:5]) :
                    is_mx8_e4 ? (&in_byte[3+:4]) :
                                1'b0;
  assign frac_nz  = |frac_aligned;
  assign is_nan   = (is_mx8_e5 & exp_ones & frac_nz) |
                    (is_mx8_e4 & exp_ones & (&frac_aligned));
  assign is_inf   = is_mx8_e5 & exp_ones & ~frac_nz;
  assign is_zero  = ~exp_nz & ~frac_nz;

  assign out_magnitude = (is_nan | is_inf) ? {`DP_MUL_LO{1'b0}} : {exp_nz, frac_aligned};
  assign out_exponent  = (is_nan | is_inf) ?
                         {{(`DP_Q_EXP_W - 1){1'b0}}, 1'b1} :
                         ((exp_nz ? exp_raw : {{(`DP_Q_EXP_W - 1){1'b0}}, 1'b1}) + exp_offset);
  assign out_sign      = in_byte[`DP_QUARTER_W-1];
  assign out_class     = is_nan  ? `DP_CLASS_NAN :
                         is_inf  ? `DP_CLASS_INF :
                         is_zero ? `DP_CLASS_ZERO :
                                   `DP_CLASS_FINITE;
  assign out_signaling = is_nan & is_mx8_e5 & ~in_byte[1];

endmodule
