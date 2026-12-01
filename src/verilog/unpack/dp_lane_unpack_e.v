`include "dp_defs.vh"

// Stage 1 dedicated E8 dual-operand unpacker (MXFP4, NVFP4, HiF4).
// Reuses dp_decode_e_nibble, pairs A/B sign XOR and HiF4 e2 shift before S1 (74 FFs/lane, saving 8 sign FFs).
// Magnitude layout: MXFP4/NVFP4 = 8x U4 I3F1, HiF4 = 8x U4 I2F2.
module dp_lane_unpack_e (
  input  wire                               clock,
  input  wire                               rst_n,

  // S0 request, packed A/B operands, and HiF4 metadata
  input  wire                               in_valid,
  input  wire [`DP_TYPE_W-1:0]              in_datatype,
  input  wire [`DP_LANE_W-1:0]              in_a,
  input  wire [`DP_LANE_W-1:0]              in_b,
  input  wire [1:0]                         in_e1_a,
  input  wire [1:0]                         in_e1_b,
  input  wire                               in_e2_a,
  input  wire                               in_e2_b,

  // S1 registered compact E8 magnitudes, paired product signs, and HiF4/FP4 coordinate shift
  output wire [`DP_E_LANES*`DP_MUL_LO-1:0]  out_a_magnitudes,
  output wire [`DP_E_LANES*`DP_MUL_LO-1:0]  out_b_magnitudes,
  output wire [`DP_E_LANES-1:0]             out_product_negative,
  output wire [1:0]                         out_shift
);

  // 1. Combinational 8-slot E decode and pre-S1 A/B sign pairing
  wire                              is_hif4;
  wire [`DP_E_LANES*`DP_MUL_LO-1:0] a_magnitudes_d;
  wire [`DP_E_LANES*`DP_MUL_LO-1:0] b_magnitudes_d;
  wire [`DP_E_LANES-1:0]            product_negative_d;
  wire [1:0]                        shift_d;

  assign is_hif4 = (in_datatype == `DP_DT_HIF4);
  assign shift_d = is_hif4 ? ({1'b0, in_e2_a} + {1'b0, in_e2_b}) : 2'd2;

  genvar element_index;
  generate
    for (element_index = 0; element_index < `DP_E_LANES; element_index = element_index + 1) begin : g_slot
      localparam integer E_LSB    = element_index * `DP_EIGHTH_W;
      localparam integer E1_INDEX = element_index / `DP_E1_GRAIN;

      wire a_sign;
      wire b_sign;

      dp_decode_e_nibble u_e_a (
        .in_nibble     (in_a[E_LSB+:`DP_EIGHTH_W]),
        .in_is_hif4    (is_hif4),
        .in_e1         (in_e1_a[E1_INDEX]),
        .out_magnitude (a_magnitudes_d[element_index*`DP_MUL_LO+:`DP_MUL_LO]),
        .out_sign      (a_sign)
      );

      dp_decode_e_nibble u_e_b (
        .in_nibble     (in_b[E_LSB+:`DP_EIGHTH_W]),
        .in_is_hif4    (is_hif4),
        .in_e1         (in_e1_b[E1_INDEX]),
        .out_magnitude (b_magnitudes_d[element_index*`DP_MUL_LO+:`DP_MUL_LO]),
        .out_sign      (b_sign)
      );

      assign product_negative_d[element_index] = a_sign ^ b_sign;
    end
  endgenerate

  // 2. Unified Stage 1 register boundary (2 bundled same-enable DFFE banks)
  wire s0_en;
  assign s0_en = rst_n & in_valid;

  dp_lib_DFFE #(.WIDTH(2 * `DP_E_LANES * `DP_MUL_LO))
  ff_s0_s1_magnitudes (.clock(clock), .in_en(s0_en), .in_d({a_magnitudes_d, b_magnitudes_d}), .out_q({out_a_magnitudes, out_b_magnitudes}));
  dp_lib_DFFE #(.WIDTH(`DP_E_LANES + 2))
  ff_s0_s1_sideband (.clock(clock), .in_en(s0_en), .in_d({product_negative_d, shift_d}), .out_q({out_product_negative, out_shift}));

endmodule
