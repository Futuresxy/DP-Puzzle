`include "dp_defs.vh"

// Dedicated Q4 lane (MXFP8/MXFP6): S1 decode/classify, S2 4x4 products & group MAX candidate,
// S3 RTZ alignment, and S4 4-input sum tree.
// S3 leaf format: S1 I2 F(LOCAL_W-2); S4 SOP format: S1 I4 F(LOCAL_W-2).
module dp_lane_q #(
  parameter integer LOCAL_W    = `DP_DEFAULT_LOCAL_W,
  parameter integer LEAF_W     = LOCAL_W + 1,
  parameter integer LANE_SOP_W = LEAF_W + $clog2(`DP_Q_LANES)
) (
  // Control and operand inputs
  input  wire                          clock,
  input  wire                          rst_n,
  input  wire                          in_valid,
  input  wire [        `DP_TYPE_W-1:0] in_datatype,
  input  wire [        `DP_LANE_W-1:0] in_a,
  input  wire [        `DP_LANE_W-1:0] in_b,

  // Stage 2 combinational group exponent MAX interface
  output wire [         `DP_Q_EXP_W:0] out_candidate,
  output wire                          out_candidate_active,
  input  wire [         `DP_Q_EXP_W:0] in_group_max,

  // Stage 4 lane SOP and sideband outputs
  output wire                          out_valid,
  output wire signed [ LANE_SOP_W-1:0] out_sop,
  output wire [         `DP_Q_EXP_W:0] out_anchor,
  output wire [     `DP_SPECIAL_W-1:0] out_special,
  output wire                          out_all_negative
);

  localparam integer PRODUCT_W   = 2 * `DP_EIGHTH_W;
  localparam integer EXPONENT_W  = `DP_Q_EXP_W + 1;
  localparam integer PRODUCT_PAD = LOCAL_W - 2 - 2 * `DP_SCALE_F;

  // Stage valid and sideband tracking
  wire                      q_request;
  wire                      r1_valid;
  wire                      r2_valid;
  wire                      r3_valid;
  wire [`DP_SPECIAL_W-1:0]  r1_special;
  wire [`DP_SPECIAL_W-1:0]  r2_special;
  wire [`DP_SPECIAL_W-1:0]  r3_special;
  wire                      r1_all_negative;
  wire                      r2_all_negative;
  wire                      r3_all_negative;
  wire [   EXPONENT_W-1:0]  r2_anchor;
  wire [   EXPONENT_W-1:0]  r3_anchor;

  assign q_request = in_valid &
                     (in_datatype >= `DP_DT_MX8_E4M3) &
                     (in_datatype <= `DP_DT_MX6_E2M3);

  // ==== Stage 1: Dedicated Q4 Unpack and Pre-Paired Special/Sign Capture ====
  wire [`DP_Q_LANES*`DP_MUL_LO-1:0]  r1_a_magnitudes;
  wire [`DP_Q_LANES*`DP_MUL_LO-1:0]  r1_b_magnitudes;
  wire [`DP_Q_LANES*`DP_Q_EXP_W-1:0] r1_a_exponents;
  wire [`DP_Q_LANES*`DP_Q_EXP_W-1:0] r1_b_exponents;
  wire [            `DP_Q_LANES-1:0] r1_negative;
  wire [            `DP_Q_LANES-1:0] r1_product_active;

  dp_lane_unpack_q u_lane_unpack (
    .clock                (clock),
    .rst_n                (rst_n),
    .in_valid             (q_request),
    .in_datatype          (in_datatype),
    .in_a                 (in_a),
    .in_b                 (in_b),
    .out_a_magnitudes     (r1_a_magnitudes),
    .out_b_magnitudes     (r1_b_magnitudes),
    .out_a_exponents      (r1_a_exponents),
    .out_b_exponents      (r1_b_exponents),
    .out_product_negative (r1_negative),
    .out_product_active   (r1_product_active),
    .out_special          (r1_special),
    .out_all_negative     (r1_all_negative)
  );

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s0_s1_valid (.clock(clock), .rst_n(rst_n), .in_d(q_request), .out_q(r1_valid));

  // ==== Stage 2: 4x4 Unsigned Multiplication and Group MAX ====
  wire [                       PRODUCT_W-1:0] r2_product  [0:`DP_Q_LANES-1];
  wire [                      EXPONENT_W-1:0] r2_exponent [0:`DP_Q_LANES-1];
  wire                                        r2_negative [0:`DP_Q_LANES-1];
  wire                                        r2_active   [0:`DP_Q_LANES-1];
  wire [`DP_Q_LANES*(EXPONENT_W+1)-1:0]       product_max_values;
  wire signed [                 EXPONENT_W:0] exponent_max;

  genvar element_index;
  generate
    for (element_index = 0; element_index < `DP_Q_LANES; element_index = element_index + 1) begin : g_s2_element
      wire [ PRODUCT_W-1:0] product_d;
      wire [EXPONENT_W-1:0] exponent_d;

      dp_mul_unsigned #(
        .A_W (`DP_EIGHTH_W),
        .B_W (`DP_EIGHTH_W)
      ) u_product (
        .in_a        (r1_a_magnitudes[element_index*`DP_MUL_LO+:`DP_MUL_LO]),
        .in_b        (r1_b_magnitudes[element_index*`DP_MUL_LO+:`DP_MUL_LO]),
        .out_product (product_d)
      );

      assign exponent_d = {1'b0, r1_a_exponents[element_index*`DP_Q_EXP_W+:`DP_Q_EXP_W]} +
                          {1'b0, r1_b_exponents[element_index*`DP_Q_EXP_W+:`DP_Q_EXP_W]};
      assign product_max_values[element_index*(EXPONENT_W+1)+:EXPONENT_W+1] = {1'b0, exponent_d};

      dp_lib_DFFE #(.WIDTH(PRODUCT_W))
      ff_s1_s2_product (.clock(clock), .in_en(rst_n & r1_valid), .in_d(product_d), .out_q(r2_product[element_index]));
      dp_lib_DFFE #(.WIDTH(EXPONENT_W))
      ff_s1_s2_exponent (.clock(clock), .in_en(rst_n & r1_valid), .in_d(exponent_d), .out_q(r2_exponent[element_index]));
      dp_lib_DFFE #(.WIDTH(1))
      ff_s1_s2_negative (.clock(clock), .in_en(rst_n & r1_valid), .in_d(r1_negative[element_index]), .out_q(r2_negative[element_index]));
      dp_lib_DFFE #(.WIDTH(1))
      ff_s1_s2_active (.clock(clock), .in_en(rst_n & r1_valid), .in_d(r1_product_active[element_index]), .out_q(r2_active[element_index]));
    end
  endgenerate

  dp_max_tree #(
    .N (`DP_Q_LANES),
    .W (EXPONENT_W + 1)
  ) u_lane_exponent_max (
    .in_values  (product_max_values),
    .in_active  (r1_product_active),
    .out_max    (exponent_max),
    .out_active (out_candidate_active)
  );

  assign out_candidate = exponent_max[EXPONENT_W-1:0];

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s1_s2_valid (.clock(clock), .rst_n(rst_n), .in_d(r1_valid), .out_q(r2_valid));
  dp_lib_DFFE #(.WIDTH(`DP_SPECIAL_W))
  ff_s1_s2_special (.clock(clock), .in_en(rst_n & r1_valid), .in_d(r1_special), .out_q(r2_special));
  dp_lib_DFFE #(.WIDTH(1))
  ff_s1_s2_all_negative (.clock(clock), .in_en(rst_n & r1_valid), .in_d(r1_all_negative), .out_q(r2_all_negative));
  dp_lib_DFFE #(.WIDTH(EXPONENT_W))
  ff_s1_s2_anchor (.clock(clock), .in_en(rst_n & r1_valid), .in_d(in_group_max), .out_q(r2_anchor));

  // ==== Stage 3: Unsigned RTZ Alignment and Signed Leaf Generation ====
  wire [`DP_Q_LANES*LEAF_W-1:0] r3_aligned_leaves;

  generate
    for (element_index = 0; element_index < `DP_Q_LANES; element_index = element_index + 1) begin : g_s3_element
      wire [        LOCAL_W-1:0] shift_input;
      wire [     EXPONENT_W-1:0] shift_distance;
      wire [        LOCAL_W-1:0] shifted_magnitude;
      wire signed [  LEAF_W-1:0] leaf_d;

      assign shift_input    = (r2_valid & r2_active[element_index]) ?
                              {r2_product[element_index], {PRODUCT_PAD{1'b0}}} :
                              {LOCAL_W{1'b0}};
      assign shift_distance = r2_active[element_index] ?
                              (r2_anchor - r2_exponent[element_index]) :
                              {EXPONENT_W{1'b0}};

      dp_rtz_shift #(
        .W       (LOCAL_W),
        .SHIFT_W (EXPONENT_W)
      ) u_local_align_shift (
        .in_magnitude  (shift_input),
        .in_shift      (shift_distance),
        .out_magnitude (shifted_magnitude)
      );

      assign leaf_d = r2_negative[element_index] ?
                      -$signed({1'b0, shifted_magnitude}) :
                      $signed({1'b0, shifted_magnitude});

      dp_lib_DFFE #(.WIDTH(LEAF_W))
      ff_s2_s3_leaf (.clock(clock), .in_en(rst_n & r2_valid), .in_d(leaf_d), .out_q(r3_aligned_leaves[element_index*LEAF_W+:LEAF_W]));
    end
  endgenerate

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s2_s3_valid (.clock(clock), .rst_n(rst_n), .in_d(r2_valid), .out_q(r3_valid));
  dp_lib_DFFE #(.WIDTH(`DP_SPECIAL_W))
  ff_s2_s3_special (.clock(clock), .in_en(rst_n & r2_valid), .in_d(r2_special), .out_q(r3_special));
  dp_lib_DFFE #(.WIDTH(1))
  ff_s2_s3_all_negative (.clock(clock), .in_en(rst_n & r2_valid), .in_d(r2_all_negative), .out_q(r3_all_negative));
  dp_lib_DFFE #(.WIDTH(EXPONENT_W))
  ff_s2_s3_anchor (.clock(clock), .in_en(rst_n & r2_valid), .in_d(r2_anchor), .out_q(r3_anchor));

  // ==== Stage 4: Balanced 4-Leaf Sum Tree ====
  wire signed [LANE_SOP_W-1:0] lane_sum_d;

  dp_sum_tree #(
    .N (`DP_Q_LANES),
    .W (LEAF_W)
  ) u_lane_sop_tree (
    .in_values (r3_aligned_leaves),
    .out_sum   (lane_sum_d)
  );

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s3_s4_valid (.clock(clock), .rst_n(rst_n), .in_d(r3_valid), .out_q(out_valid));
  dp_lib_DFFE #(.WIDTH(LANE_SOP_W))
  ff_s3_s4_sop (.clock(clock), .in_en(rst_n & r3_valid), .in_d(lane_sum_d), .out_q(out_sop));
  dp_lib_DFFE #(.WIDTH(EXPONENT_W))
  ff_s3_s4_anchor (.clock(clock), .in_en(rst_n & r3_valid), .in_d(r3_anchor), .out_q(out_anchor));
  dp_lib_DFFE #(.WIDTH(`DP_SPECIAL_W))
  ff_s3_s4_special (.clock(clock), .in_en(rst_n & r3_valid), .in_d(r3_special), .out_q(out_special));
  dp_lib_DFFE #(.WIDTH(1))
  ff_s3_s4_all_negative (.clock(clock), .in_en(rst_n & r3_valid), .in_d(r3_all_negative), .out_q(out_all_negative));

endmodule
