`include "dp_defs.vh"

// Four Q groups, native K=32 for MXFP8 and MXFP6, with FP32 accumulation.
// L=8, II=1, and synchronous active-low reset forwarded to dp_top.
module dp_top_q32 #(
  parameter integer LOCAL_W  = `DP_DEFAULT_LOCAL_W,
  parameter integer GLOBAL_W = `DP_DEFAULT_GLOBAL_W
) (
  // Clock, reset, and atomic 3-source input handshake
  input  wire                                   clock,
  input  wire                                   rst_n,
  input  wire                                   in_a_valid,
  input  wire                                   in_b_valid,
  input  wire                                   in_c_valid,
  output wire                                   out_a_ready,
  output wire                                   out_b_ready,
  output wire                                   out_c_ready,

  // Packed A/B operands, datatypes, and block scales
  input  wire [GROUPS*`DP_LANES*`DP_LANE_W-1:0] in_a,
  input  wire [GROUPS*`DP_LANES*`DP_LANE_W-1:0] in_b,
  input  wire [                 `DP_TYPE_W-1:0] in_a_datatype,
  input  wire [                 `DP_TYPE_W-1:0] in_b_datatype,
  input  wire [        GROUPS*`DP_SCALE_W-1:0]  in_scale_a,
  input  wire [        GROUPS*`DP_SCALE_W-1:0]  in_scale_b,
  input  wire [           `DP_SCALE_TYPE_W-1:0] in_scale_a_datatype,
  input  wire [           `DP_SCALE_TYPE_W-1:0] in_scale_b_datatype,

  // Accumulator C input and transaction framing
  input  wire [                 `DP_FP32_W-1:0] in_c,
  input  wire                                   in_c_datatype,
  input  wire                                   in_last,

  // Stage 8 result outputs
  output wire                                   out_valid,
  output wire [                 `DP_FP32_W-1:0] out_d,
  output wire                                   out_d_datatype,
  output wire                                   out_last
);

  localparam integer GROUPS = 4;

  dp_top #(
    .NUM_BASE_GROUPS (0),
    .NUM_QE_GROUPS   (0),
    .NUM_Q_GROUPS    (4),
    .NUM_E_GROUPS    (0),
    .LOCAL_W         (LOCAL_W),
    .GLOBAL_W        (GLOBAL_W)
  ) u_core (
    .clock               (clock),
    .rst_n               (rst_n),
    .in_a_valid          (in_a_valid),
    .in_b_valid          (in_b_valid),
    .in_c_valid          (in_c_valid),
    .out_a_ready         (out_a_ready),
    .out_b_ready         (out_b_ready),
    .out_c_ready         (out_c_ready),
    .in_a                (in_a),
    .in_b                (in_b),
    .in_a_datatype       (in_a_datatype),
    .in_b_datatype       (in_b_datatype),
    .in_scale_a          (in_scale_a),
    .in_scale_b          (in_scale_b),
    .in_scale_a_datatype (in_scale_a_datatype),
    .in_scale_b_datatype (in_scale_b_datatype),
    .in_hif4_e1_a        (1'b0),
    .in_hif4_e1_b        (1'b0),
    .in_hif4_e2_a        (1'b0),
    .in_hif4_e2_b        (1'b0),
    .in_c                (in_c),
    .in_c_datatype       (in_c_datatype),
    .in_last             (in_last),
    .out_valid           (out_valid),
    .out_d               (out_d),
    .out_d_datatype      (out_d_datatype),
    .out_last            (out_last)
  );

endmodule
