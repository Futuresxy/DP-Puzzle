`include "dp_defs.vh"

// Dedicated Q4 lane (MXFP8/MXFP6, v2.0 microarchitecture):
// S1 unpack/classify, S2 4x4 products & 4-way group MAX candidate, S3 narrow IN_W=8 RTZ shift
// with 1-level XOR ones' complement + 3b cin_sum, and S4 flat 4:2+3:2 CSA + unique 30-bit CPA.
// S3 leaf format: S1 I2 F(LOCAL_W-2); S4 SOP format: S1 I4 F(LOCAL_W-2).
module dp_lane_q #(
  parameter integer LOCAL_W    = `DP_DEFAULT_LOCAL_W,
  parameter integer LEAF_W     = LOCAL_W + 1,
  parameter integer LANE_SOP_W = LEAF_W + $clog2(`DP_Q_LANES)
) (
  // Control and operand inputs
  input  wire                         clock,
  input  wire                         rst_n,
  input  wire                         in_valid,
  input  wire [       `DP_TYPE_W-1:0] in_datatype,
  input  wire [       `DP_LANE_W-1:0] in_a,
  input  wire [       `DP_LANE_W-1:0] in_b,

  // Stage 2 combinational group exponent MAX interface
  output wire [        `DP_Q_EXP_W:0] out_candidate,
  output wire                         out_candidate_active,
  input  wire [        `DP_Q_EXP_W:0] in_group_max,

  // Stage 4 lane SOP and sideband outputs
  output wire                         out_valid,
  output wire signed [LANE_SOP_W-1:0] out_sop,
  output wire [    `DP_SPECIAL_W-1:0] out_special,
  output wire                         out_all_negative
);

  localparam integer PRODUCT_W  = 2 * `DP_EIGHTH_W; // 8 bits
  localparam integer EXPONENT_W = `DP_Q_EXP_W + 1;  // 6 bits

  // Stage valid and sideband tracking
  wire                     r1_valid;
  wire                     r2_valid;
  wire                     r3_valid;
  wire [`DP_SPECIAL_W-1:0] r1_special;
  wire [`DP_SPECIAL_W-1:0] r2_special;
  wire [`DP_SPECIAL_W-1:0] r3_special;
  wire                     r1_all_negative;
  wire                     r2_all_negative;
  wire                     r3_all_negative;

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
    .in_valid             (in_valid),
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
  ff_s0_s1_valid (.clock(clock), .rst_n(rst_n), .in_d(in_valid), .out_q(r1_valid));

  // ==== Stage 2: 4x4 Unsigned Multiplication and 4-Way Group MAX ====
  wire [`DP_Q_LANES*PRODUCT_W-1:0]      products_d;
  wire [`DP_Q_LANES*EXPONENT_W-1:0]     exponents_d;
  wire [`DP_Q_LANES*(EXPONENT_W+1)-1:0] product_max_values;
  wire signed [           EXPONENT_W:0] exponent_max;

  wire [`DP_Q_LANES*PRODUCT_W-1:0]      r2_products;
  wire [`DP_Q_LANES*EXPONENT_W-1:0]     r2_exponents;
  wire [           `DP_Q_LANES-1:0]     r2_negative;
  wire [           `DP_Q_LANES-1:0]     r2_active;
  wire [            EXPONENT_W-1:0]     r2_anchor;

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
      assign products_d[element_index*PRODUCT_W+:PRODUCT_W]                 = product_d;
      assign exponents_d[element_index*EXPONENT_W+:EXPONENT_W]              = exponent_d;
      assign product_max_values[element_index*(EXPONENT_W+1)+:EXPONENT_W+1] = {1'b0, exponent_d};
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
  dp_lib_DFFE #(.WIDTH(`DP_Q_LANES * (PRODUCT_W + EXPONENT_W + 2) + EXPONENT_W + `DP_SPECIAL_W + 1))
  ff_s1_s2_payload (.clock(clock), .in_en(rst_n & r1_valid), .in_d({products_d, exponents_d, r1_negative, r1_product_active, in_group_max, r1_special, r1_all_negative}), .out_q({r2_products, r2_exponents, r2_negative, r2_active, r2_anchor, r2_special, r2_all_negative}));

  // ==== Stage 3: Narrow IN_W=8 RTZ Alignment and Ones' Complement Leaves ====
  wire [`DP_Q_LANES*LEAF_W-1:0] leaves_d;
  wire [       `DP_Q_LANES-1:0] neg_cin;
  wire [                   2:0] cin_sum_d;
  wire [`DP_Q_LANES*LEAF_W-1:0] r3_aligned_leaves;
  wire [                   2:0] r3_cin_sum;

  generate
    for (element_index = 0; element_index < `DP_Q_LANES; element_index = element_index + 1) begin : g_s3_element
      wire [ PRODUCT_W-1:0] shift_input;
      wire [EXPONENT_W-1:0] shift_distance;
      wire [   LOCAL_W-1:0] shifted_magnitude;
      wire                  neg_active;

      assign shift_input    = (r2_valid & r2_active[element_index]) ?
                              r2_products[element_index*PRODUCT_W+:PRODUCT_W] :
                              {PRODUCT_W{1'b0}};
      assign shift_distance = r2_active[element_index] ?
                              (r2_anchor - r2_exponents[element_index*EXPONENT_W+:EXPONENT_W]) :
                              {EXPONENT_W{1'b0}};

      // Narrow IN_W=8 lets synthesis prune 19 constant-zero LSB inputs per barrel shifter
      dp_rtz_shift #(
        .W       (LOCAL_W),
        .SHIFT_W (EXPONENT_W),
        .IN_W    (PRODUCT_W)
      ) u_local_align_shift (
        .in_magnitude  (shift_input),
        .in_shift      (shift_distance),
        .out_magnitude (shifted_magnitude)
      );

      // 1-level XOR ones' complement eliminates 4x28b carry chains; +1 absorbed in S4 CSA
      assign neg_active                                = r2_active[element_index] & r2_negative[element_index];
      assign leaves_d[element_index*LEAF_W+:LEAF_W]    = neg_active ? ~{1'b0, shifted_magnitude} : {1'b0, shifted_magnitude};
      assign neg_cin[element_index]                    = neg_active;
    end
  endgenerate

  assign cin_sum_d = {2'b00, neg_cin[0]} + {2'b00, neg_cin[1]} + {2'b00, neg_cin[2]} + {2'b00, neg_cin[3]};

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s2_s3_valid (.clock(clock), .rst_n(rst_n), .in_d(r2_valid), .out_q(r3_valid));
  dp_lib_DFFE #(.WIDTH(`DP_Q_LANES * LEAF_W + 3 + `DP_SPECIAL_W + 1))
  ff_s2_s3_payload (.clock(clock), .in_en(rst_n & r2_valid), .in_d({leaves_d, cin_sum_d, r2_special, r2_all_negative}), .out_q({r3_aligned_leaves, r3_cin_sum, r3_special, r3_all_negative}));

  // ==== Stage 4: Flat 4:2 + 3:2 CSA Compression and Unique CPA ====
  wire [       LANE_SOP_W-1:0] leaf0_ext;
  wire [       LANE_SOP_W-1:0] leaf1_ext;
  wire [       LANE_SOP_W-1:0] leaf2_ext;
  wire [       LANE_SOP_W-1:0] leaf3_ext;
  wire [       LANE_SOP_W-1:0] csa42_sum;
  wire [       LANE_SOP_W-1:0] csa42_carry;
  wire [       LANE_SOP_W-1:0] csa32_sum;
  wire [       LANE_SOP_W-1:0] csa32_carry;
  wire signed [LANE_SOP_W-1:0] lane_sum_d;

  assign leaf0_ext = {{2{r3_aligned_leaves[0*LEAF_W+LEAF_W-1]}}, r3_aligned_leaves[0*LEAF_W+:LEAF_W]};
  assign leaf1_ext = {{2{r3_aligned_leaves[1*LEAF_W+LEAF_W-1]}}, r3_aligned_leaves[1*LEAF_W+:LEAF_W]};
  assign leaf2_ext = {{2{r3_aligned_leaves[2*LEAF_W+LEAF_W-1]}}, r3_aligned_leaves[2*LEAF_W+:LEAF_W]};
  assign leaf3_ext = {{2{r3_aligned_leaves[3*LEAF_W+LEAF_W-1]}}, r3_aligned_leaves[3*LEAF_W+:LEAF_W]};

  dp_csa_4to2 #(
    .W (LANE_SOP_W)
  ) u_leaf_csa42 (
    .in_a      (leaf0_ext),
    .in_b      (leaf1_ext),
    .in_c      (leaf2_ext),
    .in_d      (leaf3_ext),
    .out_sum   (csa42_sum),
    .out_carry (csa42_carry)
  );

  dp_csa_3to2 #(
    .W (LANE_SOP_W)
  ) u_cin_csa32 (
    .in_a      (csa42_sum),
    .in_b      (csa42_carry),
    .in_c      ({{(LANE_SOP_W - 3){1'b0}}, r3_cin_sum}),
    .out_sum   (csa32_sum),
    .out_carry (csa32_carry)
  );

  assign lane_sum_d = $signed(csa32_sum + csa32_carry);

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s3_s4_valid (.clock(clock), .rst_n(rst_n), .in_d(r3_valid), .out_q(out_valid));
  dp_lib_DFFE #(.WIDTH(LANE_SOP_W + `DP_SPECIAL_W + 1))
  ff_s3_s4_payload (.clock(clock), .in_en(rst_n & r3_valid), .in_d({lane_sum_d, r3_special, r3_all_negative}), .out_q({out_sop, out_special, out_all_negative}));

endmodule
