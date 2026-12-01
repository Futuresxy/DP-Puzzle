`include "dp_defs.vh"

// Pure combinational single-nibble E-family decoder (MXFP4, NVFP4, HiF4).
// Shared across All, QE, and E-only unpackers; merges MXFP4/NVFP4 into one E2M1 LUT.
// Output magnitude is U4: MXFP4/NVFP4 = I3F1 ({0,1,2,3,4,6,8,12}), HiF4 = I2F2 (payload << e1).
module dp_decode_e_nibble (
  input  wire [`DP_EIGHTH_W-1:0] in_nibble,
  input  wire                    in_is_hif4,
  input  wire                    in_e1,
  output wire [`DP_MUL_LO-1:0]   out_magnitude,
  output wire                    out_sign
);

  wire [`DP_E_PAYLOAD_W-1:0] payload;
  wire [`DP_MUL_LO-1:0]      e2m1_mag;
  wire [`DP_MUL_LO-1:0]      hif4_mag;

  assign payload       = in_nibble[`DP_E_PAYLOAD_W-1:0];
  assign e2m1_mag      = (payload < 3'd5)  ? {1'b0, payload} :
                         (payload == 3'd5) ? 4'd6 :
                         (payload == 3'd6) ? 4'd8 :
                                             4'd12;
  assign hif4_mag      = in_e1 ? {payload, 1'b0} : {1'b0, payload};

  assign out_magnitude = in_is_hif4 ? hif4_mag : e2m1_mag;
  assign out_sign      = in_nibble[`DP_E_SIGN_BIT];

endmodule
