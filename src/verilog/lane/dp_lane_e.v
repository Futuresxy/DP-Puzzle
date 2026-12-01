`include "dp_defs.vh"

// Dedicated E8 lane (MXFP4/NVFP4/HiF4, v2.0 microarchitecture):
// S1 unpack & pre-paired sign/shift, S2 4x4 multiply & single-adder fused (+/-a +/- b) pair sum,
// S3 flat 4:2 CSA + single 12-bit CPA + 3-way constant-splice e2 coordinate fusion into S1I9F4.
// Precision    | Input S | I | F | Product S | I | F | Pair S | I | F | Lane S | I | F
// ------------ | ------- | - | - | --------- | - | - | ------ | - | - | ------ | - | -
// MXFP4/NVFP4  | 0       | 3 | 1 | 0         | 6 | 2 | 1      | 7 | 2 | 1      | 9 | 2
// HiF4 (e1 in) | 0       | 2 | 2 | 0         | 4 | 4 | 1      | 5 | 4 | 1      | 7 | 4
// Output after S3 e2 fusion: TC S1I9F4 (14 bits).
module dp_lane_e (
  input  wire                  clock,
  input  wire                  rst_n,
  input  wire                  in_valid,
  input  wire [`DP_TYPE_W-1:0] in_datatype,
  input  wire [`DP_LANE_W-1:0] in_a,
  input  wire [`DP_LANE_W-1:0] in_b,
  input  wire [           1:0] in_e1_a,
  input  wire [           1:0] in_e1_b,
  input  wire                  in_e2_a,
  input  wire                  in_e2_b,
  output wire                  out_valid,
  output wire                  out_all_negative,
  output wire signed [   13:0] out_sop
);

  localparam integer PRODUCT_W = 2 * `DP_MUL_LO;
  localparam integer PAIRS     = `DP_E_LANES / 2;
  localparam integer PAIR_W    = PRODUCT_W + 2;
  localparam integer LANE_W    = PAIR_W + $clog2(PAIRS);
  localparam integer FUSED_W   = LANE_W + `DP_E_GUARD;

  // Stage valid pipeline tracking (r1..r3)
  wire r1_valid;
  wire r2_valid;
  wire r3_valid;

  // ==== Stage 1: Dedicated E8 Unpack and Pre-Paired Sign/Shift Capture ====
  wire [`DP_E_LANES*`DP_MUL_LO-1:0] r1_a_mantissas;
  wire [`DP_E_LANES*`DP_MUL_LO-1:0] r1_b_mantissas;
  wire [           `DP_E_LANES-1:0] r1_product_negative;
  wire [                       1:0] r1_shift;

  dp_lane_unpack_e u_lane_unpack (
    .clock                (clock),
    .rst_n                (rst_n),
    .in_valid             (in_valid),
    .in_datatype          (in_datatype),
    .in_a                 (in_a),
    .in_b                 (in_b),
    .in_e1_a              (in_e1_a),
    .in_e1_b              (in_e1_b),
    .in_e2_a              (in_e2_a),
    .in_e2_b              (in_e2_b),
    .out_a_magnitudes     (r1_a_mantissas),
    .out_b_magnitudes     (r1_b_mantissas),
    .out_product_negative (r1_product_negative),
    .out_shift            (r1_shift)
  );

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s0_s1_valid (.clock(clock), .rst_n(rst_n), .in_d(in_valid), .out_q(r1_valid));

  // ==== Stage 2: 4x4 Unsigned Multiplication and Fused (+/-a +/- b) Pair Adders ====
  wire [`DP_E_LANES*PRODUCT_W-1:0] product_magnitudes;
  wire [         PAIRS*PAIR_W-1:0] pairs_d;
  wire [         PAIRS*PAIR_W-1:0] r2_pairs;
  wire                             r2_all_negative;
  wire [                      1:0] r2_shift;

  genvar element_index;
  generate
    for (element_index = 0; element_index < `DP_E_LANES; element_index = element_index + 1) begin : g_product
      dp_mul_unsigned #(
        .A_W (`DP_MUL_LO),
        .B_W (`DP_MUL_LO)
      ) u_element_mul (
        .in_a        (r1_a_mantissas[element_index*`DP_MUL_LO+:`DP_MUL_LO]),
        .in_b        (r1_b_mantissas[element_index*`DP_MUL_LO+:`DP_MUL_LO]),
        .out_product (product_magnitudes[element_index*PRODUCT_W+:PRODUCT_W])
      );
    end

    // Fused (+/-a +/- b) eliminates all 8 separate 9-bit two's-complement negators:
    // (+/-a) + (+/-b) = (a ^ neg_a) + (b ^ neg_b) + {neg_a & neg_b, neg_a ^ neg_b}
    for (element_index = 0; element_index < PAIRS; element_index = element_index + 1) begin : g_pair
      wire [PRODUCT_W-1:0] mag_a;
      wire [PRODUCT_W-1:0] mag_b;
      wire                 neg_a;
      wire                 neg_b;
      wire [   PAIR_W-1:0] inv_a;
      wire [   PAIR_W-1:0] inv_b;
      wire [   PAIR_W-1:0] cin_ab;

      assign mag_a  = product_magnitudes[(2*element_index)*PRODUCT_W+:PRODUCT_W];
      assign mag_b  = product_magnitudes[(2*element_index+1)*PRODUCT_W+:PRODUCT_W];
      assign neg_a  = r1_product_negative[2*element_index];
      assign neg_b  = r1_product_negative[2*element_index+1];
      assign inv_a  = neg_a ? ~{2'b00, mag_a} : {2'b00, mag_a};
      assign inv_b  = neg_b ? ~{2'b00, mag_b} : {2'b00, mag_b};
      assign cin_ab = {{(PAIR_W - 2){1'b0}}, (neg_a & neg_b), (neg_a ^ neg_b)};
      assign pairs_d[element_index*PAIR_W+:PAIR_W] = inv_a + inv_b + cin_ab;
    end
  endgenerate

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s1_s2_valid (.clock(clock), .rst_n(rst_n), .in_d(r1_valid), .out_q(r2_valid));
  dp_lib_DFFE #(.WIDTH(PAIRS * PAIR_W + 1 + 2))
  ff_s1_s2_payload (.clock(clock), .in_en(rst_n & r1_valid), .in_d({pairs_d, (&r1_product_negative), r1_shift}), .out_q({r2_pairs, r2_all_negative, r2_shift}));

  // ==== Stage 3: Flat 4:2 CSA + Single 12-bit CPA + S3 e2 Coordinate Fusion ====
  wire [       LANE_W-1:0] pair0_ext;
  wire [       LANE_W-1:0] pair1_ext;
  wire [       LANE_W-1:0] pair2_ext;
  wire [       LANE_W-1:0] pair3_ext;
  wire [       LANE_W-1:0] csa_sum;
  wire [       LANE_W-1:0] csa_carry;
  wire signed [LANE_W-1:0] lane_sum_d;
  wire signed [FUSED_W-1:0] lane_fused_d;
  wire signed [FUSED_W-1:0] r3_fused_sum;
  wire                      r3_all_negative;

  assign pair0_ext = {{2{r2_pairs[0*PAIR_W+PAIR_W-1]}}, r2_pairs[0*PAIR_W+:PAIR_W]};
  assign pair1_ext = {{2{r2_pairs[1*PAIR_W+PAIR_W-1]}}, r2_pairs[1*PAIR_W+:PAIR_W]};
  assign pair2_ext = {{2{r2_pairs[2*PAIR_W+PAIR_W-1]}}, r2_pairs[2*PAIR_W+:PAIR_W]};
  assign pair3_ext = {{2{r2_pairs[3*PAIR_W+PAIR_W-1]}}, r2_pairs[3*PAIR_W+:PAIR_W]};

  dp_csa_4to2 #(
    .W (LANE_W)
  ) u_pair_csa42 (
    .in_a      (pair0_ext),
    .in_b      (pair1_ext),
    .in_c      (pair2_ext),
    .in_d      (pair3_ext),
    .out_sum   (csa_sum),
    .out_carry (csa_carry)
  );

  assign lane_sum_d = $signed(csa_sum + csa_carry);

  dp_lane_e_shift #(
    .IN_W  (LANE_W),
    .OUT_W (FUSED_W)
  ) u_lane_coordinate_shift (
    .in_sum   (lane_sum_d),
    .in_shift (r2_shift),
    .out_sum  (lane_fused_d)
  );

  dp_lib_DFFRU #(.WIDTH(1))
  ff_s2_s3_valid (.clock(clock), .rst_n(rst_n), .in_d(r2_valid), .out_q(r3_valid));
  dp_lib_DFFE #(.WIDTH(FUSED_W + 1))
  ff_s2_s3_payload (.clock(clock), .in_en(rst_n & r2_valid), .in_d({lane_fused_d, r2_all_negative}), .out_q({r3_fused_sum, r3_all_negative}));

  assign out_valid        = r3_valid;
  assign out_all_negative = r3_all_negative;
  assign out_sop          = r3_fused_sum;

endmodule
