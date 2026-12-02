`include "dp_defs.vh"

// Unified Parameterized Multi-Ratio DP Top (v2.1 microarchitecture).
// Single RTL source capable of generating any homogeneous or heterogeneous precision-ratio DP:
//   - Baseline T8H16Q32E64:  NUM_BASE_GROUPS=4  (default, 100% compatible with K_FP16=16)
//   - E64 / Q32E64 / Q64:    NUM_BASE_GROUPS=0, NUM_E=4 / NUM_QE=4 / NUM_Q=8 (auto ENABLE_INT8=0)
//   - E96 / E128 / E192/256: NUM_BASE_GROUPS=4, NUM_E_GROUPS=2 / 4 / 8 / 12
//   - Q64E64 / Q64E128:      NUM_BASE_GROUPS=4, NUM_Q_GROUPS=4 / NUM_QE_GROUPS=4
//   - Q96E192 / Q128E256:    NUM_BASE_GROUPS=4, NUM_QE_GROUPS=8 / 12
//   - Arbitrary mixed ratio: any (NUM_BASE, NUM_QE, NUM_Q, NUM_E) with TOTAL_GROUPS in 1..16
//
// Group index ordering (contiguous): [0..BASE-1] BASE -> [QE] -> [Q] -> [E] -> [TOTAL] C.
// Fixed latency L=8, II=1, atomic 3-source input handshake, 1-bit C/D type (FP32/INT32), no out_ready.
// S7 final SOP format (N = TOTAL_GROUPS + 1, L = ceil(log2(N))):
// - All floating modes: S1 I(1+L) F(GLOBAL_W-2)
// - INT8 + INT32:       S1 I(32+L) F(GLOBAL_W-33)
module dp_top #(
  // Compute-ratio composition parameters (TOTAL_GROUPS must be in 1..16)
  parameter integer K_FP16          = `DP_DEFAULT_K,                  // Base FP16 K (default 16 -> 4 base groups)
  parameter integer NUM_BASE_GROUPS = K_FP16 / `DP_GROUP_H,           // Full-precision T2H4Q8E16 + INT8 groups
  parameter integer NUM_QE_GROUPS   = 0,                              // Mixed Q8E16 groups
  parameter integer NUM_Q_GROUPS    = 0,                              // Dedicated Q8 groups
  parameter integer NUM_E_GROUPS    = 0,                              // Dedicated E16 groups
  parameter integer ENABLE_INT8     = (NUM_BASE_GROUPS > 0) ? 1 : 0,  // 0 statically prunes INT8/INT32 datapath

  // Alignment window parameters (v2.0 B200-parity defaults: S3=27, S6=36b shifter)
  parameter integer LOCAL_W         = `DP_DEFAULT_LOCAL_W,
  parameter integer GLOBAL_W        = `DP_DEFAULT_GLOBAL_W,

  // Derived compile-time port widths (do not override manually)
  parameter integer TOTAL_GROUPS    = NUM_BASE_GROUPS + NUM_QE_GROUPS + NUM_Q_GROUPS + NUM_E_GROUPS,
  parameter integer HIF4_GROUPS     = NUM_BASE_GROUPS + NUM_QE_GROUPS + NUM_E_GROUPS,
  parameter integer DATA_W          = TOTAL_GROUPS * `DP_LANES * `DP_LANE_W,
  parameter integer SCALE_BUS_W     = TOTAL_GROUPS * `DP_SCALE_W,
  parameter integer HIF4_E1_W       = (HIF4_GROUPS > 0) ? (HIF4_GROUPS * 4) : 1,
  parameter integer HIF4_E2_W       = (HIF4_GROUPS > 0) ? (HIF4_GROUPS * 2) : 1
) (
  // Clock, reset, and atomic 3-source input handshake
  input  wire                        clock,
  input  wire                        rst_n,
  input  wire                        in_a_valid,
  input  wire                        in_b_valid,
  input  wire                        in_c_valid,
  output wire                        out_a_ready,
  output wire                        out_b_ready,
  output wire                        out_c_ready,

  // Packed A/B operands, datatypes, block scales, and HiF4 shared exponents
  input  wire [         DATA_W-1:0]  in_a,
  input  wire [         DATA_W-1:0]  in_b,
  input  wire [      `DP_TYPE_W-1:0] in_a_datatype,
  input  wire [      `DP_TYPE_W-1:0] in_b_datatype,
  input  wire [    SCALE_BUS_W-1:0]  in_scale_a,
  input  wire [    SCALE_BUS_W-1:0]  in_scale_b,
  input  wire [`DP_SCALE_TYPE_W-1:0] in_scale_a_datatype,
  input  wire [`DP_SCALE_TYPE_W-1:0] in_scale_b_datatype,
  input  wire [      HIF4_E1_W-1:0]  in_hif4_e1_a,
  input  wire [      HIF4_E1_W-1:0]  in_hif4_e1_b,
  input  wire [      HIF4_E2_W-1:0]  in_hif4_e2_a,
  input  wire [      HIF4_E2_W-1:0]  in_hif4_e2_b,

  // Accumulator C input (1-bit datatype: FP32=0 / INT32=1) and transaction framing
  input  wire [      `DP_FP32_W-1:0] in_c,
  input  wire                        in_c_datatype,
  input  wire                        in_last,

  // Stage 8 result outputs
  output wire                        out_valid,
  output wire [      `DP_FP32_W-1:0] out_d,
  output wire                        out_d_datatype,
  output wire                        out_last
);

  `include "dp_functions.vh"

  // ---- Derived Compile-Time Geometry and Capabilities ----
  localparam integer QE_LO          = NUM_BASE_GROUPS;
  localparam integer Q_LO           = NUM_BASE_GROUPS + NUM_QE_GROUPS;
  localparam integer E_LO           = NUM_BASE_GROUPS + NUM_QE_GROUPS + NUM_Q_GROUPS;

  localparam integer ALLOW_TH       = (NUM_BASE_GROUPS > 0) ? 1 : 0;
  localparam integer ALLOW_INT8     = ((NUM_BASE_GROUPS > 0) && (ENABLE_INT8 != 0)) ? 1 : 0;
  localparam integer ALLOW_Q        = ((NUM_BASE_GROUPS + NUM_QE_GROUPS + NUM_Q_GROUPS) > 0) ? 1 : 0;
  localparam integer ALLOW_E        = ((NUM_BASE_GROUPS + NUM_QE_GROUPS + NUM_E_GROUPS) > 0) ? 1 : 0;
  localparam integer HAS_HETERO     = (((NUM_BASE_GROUPS > 0) && ((NUM_QE_GROUPS + NUM_Q_GROUPS + NUM_E_GROUPS) > 0)) ||
                                       ((NUM_QE_GROUPS > 0)   && ((NUM_Q_GROUPS + NUM_E_GROUPS) > 0)) ||
                                       ((NUM_Q_GROUPS > 0)    && (NUM_E_GROUPS > 0))) ? 1 : 0;

  localparam integer GROUP_W        = LOCAL_W + 1 + $clog2(`DP_Q_LANES) + $clog2(`DP_LANES);
  localparam integer GROUP_MAG_W    = GROUP_W - 1;
  localparam integer GLOBAL_MAG_W   = GLOBAL_W - 1;
  localparam integer N              = TOTAL_GROUPS + 1;
  localparam integer SUM_W          = GLOBAL_W + $clog2(N);
  localparam integer ANCHOR_W       = anchor_width(GLOBAL_MAG_W);
  localparam integer CIN_W          = $clog2(N + 1);
  localparam integer INT_GROUP_F    = GROUP_W - 1 - `DP_INT_PRODUCT_W - $clog2(`DP_Q_LANES);
  localparam integer INT_GLOBAL_F   = (GLOBAL_MAG_W >= `DP_FP32_W) ? (GLOBAL_MAG_W - `DP_FP32_W) : 0;

  // ==== Input Protocol, Compile-Time Format Legality, and Atomic Handshake ====
  wire in_is_th;
  wire in_is_q;
  wire in_is_e;
  wire in_is_int8;
  wire scale_none;
  wire scale_e8m0;
  wire scale_e4m3;
  wire scale_e6m2;
  wire format_scale_legal;
  wire tuple_legal;
  wire req_fire;

  assign in_is_th           = (in_a_datatype <= `DP_DT_BF16);
  assign in_is_q            = (in_a_datatype >= `DP_DT_MX8_E4M3) & (in_a_datatype <= `DP_DT_MX6_E2M3);
  assign in_is_e            = (in_a_datatype >= `DP_DT_MXFP4) & (in_a_datatype <= `DP_DT_HIF4);
  assign in_is_int8         = (in_a_datatype == `DP_DT_INT8);
  assign scale_none         = (in_scale_a_datatype == `DP_SC_NONE) & (in_scale_b_datatype == `DP_SC_NONE);
  assign scale_e8m0         = (in_scale_a_datatype == `DP_SC_E8M0) & (in_scale_b_datatype == `DP_SC_E8M0);
  assign scale_e4m3         = (in_scale_a_datatype == `DP_SC_E4M3) & (in_scale_b_datatype == `DP_SC_E4M3);
  assign scale_e6m2         = (in_scale_a_datatype == `DP_SC_E6M2) & (in_scale_b_datatype == `DP_SC_E6M2);
  assign format_scale_legal = (scale_none & (((ALLOW_TH != 0) & in_is_th) |
                                              ((ALLOW_INT8 != 0) & in_is_int8))) |
                              (scale_e8m0 & (((ALLOW_Q != 0) & in_is_q) |
                                              ((ALLOW_E != 0) & (in_a_datatype == `DP_DT_MXFP4)))) |
                              (scale_e4m3 & (ALLOW_E != 0) & (in_a_datatype == `DP_DT_NVFP4)) |
                              (scale_e6m2 & (ALLOW_E != 0) & (in_a_datatype == `DP_DT_HIF4));
  assign tuple_legal        = format_scale_legal &
                              (in_a_datatype == in_b_datatype) &
                              (in_c_datatype == ((ALLOW_INT8 != 0) & in_is_int8));
  assign req_fire           = rst_n & in_a_valid & in_b_valid & in_c_valid & tuple_legal;

  assign out_a_ready = req_fire;
  assign out_b_ready = req_fire;
  assign out_c_ready = req_fire;

  // ==== Pipeline Control, Participation Class, and Raw C Delay Tracking (r1..r8) ====
  wire                  r1_valid;
  wire                  r2_valid;
  wire                  r3_valid;
  wire                  r4_valid;
  wire                  r5_valid;
  wire                  r6_valid;
  wire                  r7_valid;
  wire                  r8_valid;
  wire                  r1_last;
  wire                  r2_last;
  wire                  r3_last;
  wire                  r4_last;
  wire                  r5_last;
  wire                  r6_last;
  wire                  r7_last;
  wire                  r8_last;
  wire                  r1_is_int8;
  wire                  r2_is_int8;
  wire                  r3_is_int8;
  wire                  r4_is_int8;
  wire                  r5_is_int8;
  wire                  r6_is_int8;
  wire                  r7_is_int8;
  wire                  r8_is_int8;
  wire [           1:0] r1_qe_class; // {is_q, is_e} for heterogeneous group participation masking
  wire [           1:0] r2_qe_class;
  wire [           1:0] r3_qe_class;
  wire [           1:0] r4_qe_class;
  wire [           1:0] r5_qe_class;
  wire [           1:0] r6_qe_class;
  wire [`DP_FP32_W-1:0] r1_c_raw;
  wire [`DP_FP32_W-1:0] r2_c_raw;
  wire [`DP_FP32_W-1:0] r3_c_raw;
  wire [`DP_FP32_W-1:0] r4_c_raw;

  // Packed valid bus alias probed by testbench trace hooks
  wire [`DP_BASE_LATENCY-1:0] valid_q;

  assign valid_q        = {r8_valid, r7_valid, r6_valid, r5_valid, r4_valid, r3_valid, r2_valid, r1_valid};
  assign out_valid      = r8_valid;
  assign out_last       = r8_last & r8_valid;
  assign out_d_datatype = r8_is_int8;

  // Stages 1-4 valid/last and raw C delay registers
  dp_lib_DFFRU #(.WIDTH(2))
  ff_s0_s1_ctrl (.clock(clock), .rst_n(rst_n), .in_d({req_fire, req_fire & in_last}), .out_q({r1_valid, r1_last}));
  dp_lib_DFFE #(.WIDTH(`DP_FP32_W))
  ff_s0_s1_c_raw (.clock(clock), .in_en(rst_n & req_fire), .in_d(in_c), .out_q(r1_c_raw));

  dp_lib_DFFRU #(.WIDTH(2))
  ff_s1_s2_ctrl (.clock(clock), .rst_n(rst_n), .in_d({r1_valid, r1_last}), .out_q({r2_valid, r2_last}));
  dp_lib_DFFE #(.WIDTH(`DP_FP32_W))
  ff_s1_s2_c_raw (.clock(clock), .in_en(rst_n & r1_valid), .in_d(r1_c_raw), .out_q(r2_c_raw));

  dp_lib_DFFRU #(.WIDTH(2))
  ff_s2_s3_ctrl (.clock(clock), .rst_n(rst_n), .in_d({r2_valid, r2_last}), .out_q({r3_valid, r3_last}));
  dp_lib_DFFE #(.WIDTH(`DP_FP32_W))
  ff_s2_s3_c_raw (.clock(clock), .in_en(rst_n & r2_valid), .in_d(r2_c_raw), .out_q(r3_c_raw));

  dp_lib_DFFRU #(.WIDTH(2))
  ff_s3_s4_ctrl (.clock(clock), .rst_n(rst_n), .in_d({r3_valid, r3_last}), .out_q({r4_valid, r4_last}));
  dp_lib_DFFE #(.WIDTH(`DP_FP32_W))
  ff_s3_s4_c_raw (.clock(clock), .in_en(rst_n & r3_valid), .in_d(r3_c_raw), .out_q(r4_c_raw));

  // Optional INT8/INT32 datatype pipeline (completely pruned when ALLOW_INT8 == 0)
  generate
    if (ALLOW_INT8 != 0) begin : g_int8_type_pipe
      dp_lib_DFFRE #(.WIDTH(1))
      ff_s0_s1_c_datatype (.clock(clock), .rst_n(rst_n), .in_en(req_fire), .in_d(in_c_datatype), .out_q(r1_is_int8));
      dp_lib_DFFRE #(.WIDTH(1))
      ff_s1_s2_c_datatype (.clock(clock), .rst_n(rst_n), .in_en(r1_valid), .in_d(r1_is_int8), .out_q(r2_is_int8));
      dp_lib_DFFRE #(.WIDTH(1))
      ff_s2_s3_c_datatype (.clock(clock), .rst_n(rst_n), .in_en(r2_valid), .in_d(r2_is_int8), .out_q(r3_is_int8));
      dp_lib_DFFRE #(.WIDTH(1))
      ff_s3_s4_c_datatype (.clock(clock), .rst_n(rst_n), .in_en(r3_valid), .in_d(r3_is_int8), .out_q(r4_is_int8));
      dp_lib_DFFRE #(.WIDTH(1))
      ff_s4_s5_c_datatype (.clock(clock), .rst_n(rst_n), .in_en(r4_valid), .in_d(r4_is_int8), .out_q(r5_is_int8));
      dp_lib_DFFRE #(.WIDTH(1))
      ff_s5_s6_c_datatype (.clock(clock), .rst_n(rst_n), .in_en(r5_valid), .in_d(r5_is_int8), .out_q(r6_is_int8));
      dp_lib_DFFRE #(.WIDTH(1))
      ff_s6_s7_c_datatype (.clock(clock), .rst_n(rst_n), .in_en(r6_valid), .in_d(r6_is_int8), .out_q(r7_is_int8));
      dp_lib_DFFRE #(.WIDTH(1))
      ff_s7_s8_c_datatype (.clock(clock), .rst_n(rst_n), .in_en(r7_valid), .in_d(r7_is_int8), .out_q(r8_is_int8));
    end else begin : g_fp_only_type
      assign r1_is_int8 = 1'b0;
      assign r2_is_int8 = 1'b0;
      assign r3_is_int8 = 1'b0;
      assign r4_is_int8 = 1'b0;
      assign r5_is_int8 = 1'b0;
      assign r6_is_int8 = 1'b0;
      assign r7_is_int8 = 1'b0;
      assign r8_is_int8 = 1'b0;
    end
  endgenerate

  // Optional 2-bit {is_q, is_e} participation class pipeline (only synthesized for heterogeneous ratios)
  generate
    if (HAS_HETERO != 0) begin : g_hetero_class_pipe
      dp_lib_DFFE #(.WIDTH(2))
      ff_s0_s1_qe_class (.clock(clock), .in_en(rst_n & req_fire), .in_d({in_is_q, in_is_e}), .out_q(r1_qe_class));
      dp_lib_DFFE #(.WIDTH(2))
      ff_s1_s2_qe_class (.clock(clock), .in_en(rst_n & r1_valid), .in_d(r1_qe_class), .out_q(r2_qe_class));
      dp_lib_DFFE #(.WIDTH(2))
      ff_s2_s3_qe_class (.clock(clock), .in_en(rst_n & r2_valid), .in_d(r2_qe_class), .out_q(r3_qe_class));
      dp_lib_DFFE #(.WIDTH(2))
      ff_s3_s4_qe_class (.clock(clock), .in_en(rst_n & r3_valid), .in_d(r3_qe_class), .out_q(r4_qe_class));
      dp_lib_DFFE #(.WIDTH(2))
      ff_s4_s5_qe_class (.clock(clock), .in_en(rst_n & r4_valid), .in_d(r4_qe_class), .out_q(r5_qe_class));
      dp_lib_DFFE #(.WIDTH(2))
      ff_s5_s6_qe_class (.clock(clock), .in_en(rst_n & r5_valid), .in_d(r5_qe_class), .out_q(r6_qe_class));
    end else begin : g_homo_class
      assign r1_qe_class = 2'b11;
      assign r2_qe_class = 2'b11;
      assign r3_qe_class = 2'b11;
      assign r4_qe_class = 2'b11;
      assign r5_qe_class = 2'b11;
      assign r6_qe_class = 2'b11;
    end
  endgenerate

  // ==== Stages 1-5: Parameterized Heterogeneous Group Array (BASE -> QE -> Q -> E) ====
  wire [  N*GLOBAL_MAG_W-1:0] source_magnitude;
  wire [      N*ANCHOR_W-1:0] source_anchor;
  wire [      N*ANCHOR_W-1:0] source_compare_exp;
  wire [               N-1:0] source_negative;
  wire [N*`DP_SPECIAL_W-1:0]  source_special;
  wire [               N-1:0] source_finite_nonzero;
  wire [               N-1:0] s5_source_active;
  wire [               N-1:0] s6_source_active;

  genvar group_index;
  generate
    for (group_index = 0; group_index < TOTAL_GROUPS; group_index = group_index + 1) begin : g_group
      wire [     GROUP_MAG_W-1:0] group_align_magnitude;
      wire signed [ ANCHOR_W-1:0] group_align_anchor;
      wire signed [ ANCHOR_W-1:0] group_align_compare_exp;
      wire                        group_align_negative;
      wire                        group_top_valid;
      wire [   `DP_SPECIAL_W-1:0] group_align_special;

      if (group_index < QE_LO) begin : g_base
        // Base full-precision group (T2H4Q8E16 + INT8): participates on all legal requests
        dp_group #(
          .LOCAL_W  (LOCAL_W),
          .ANCHOR_W (ANCHOR_W)
        ) u_group_unit (
          .clock             (clock),
          .rst_n             (rst_n),
          .in_valid          (req_fire),
          .in_datatype       (in_a_datatype),
          .in_a              (in_a[group_index*`DP_LANES*`DP_LANE_W+:`DP_LANES*`DP_LANE_W]),
          .in_b              (in_b[group_index*`DP_LANES*`DP_LANE_W+:`DP_LANES*`DP_LANE_W]),
          .in_scale_a        (in_scale_a[group_index*`DP_SCALE_W+:`DP_SCALE_W]),
          .in_scale_b        (in_scale_b[group_index*`DP_SCALE_W+:`DP_SCALE_W]),
          .in_scale_datatype (in_scale_a_datatype),
          .in_e1_a           (in_hif4_e1_a[group_index*4+:4]),
          .in_e1_b           (in_hif4_e1_b[group_index*4+:4]),
          .in_e2_a           (in_hif4_e2_a[group_index*2+:2]),
          .in_e2_b           (in_hif4_e2_b[group_index*2+:2]),
          .out_valid         (group_top_valid),
          .out_negative      (group_align_negative),
          .out_finite_nonzero (source_finite_nonzero[group_index]),
          .out_magnitude     (group_align_magnitude),
          .out_anchor        (group_align_anchor),
          .out_compare_exp   (group_align_compare_exp),
          .out_special       (group_align_special)
        );

        assign s5_source_active[group_index] = 1'b1;
        assign s6_source_active[group_index] = 1'b1;

        if (ALLOW_INT8 != 0) begin : g_base_int_mag
          if (GLOBAL_MAG_W > GROUP_MAG_W) begin : g_pad_base_mag
            assign source_magnitude[group_index*GLOBAL_MAG_W+:GLOBAL_MAG_W] = r5_is_int8 ?
              (({{(GLOBAL_MAG_W - GROUP_MAG_W){1'b0}}, group_align_magnitude} >> INT_GROUP_F) << INT_GLOBAL_F) :
              {group_align_magnitude, {(GLOBAL_MAG_W - GROUP_MAG_W){1'b0}}};
          end else begin : g_exact_base_mag
            assign source_magnitude[group_index*GLOBAL_MAG_W+:GLOBAL_MAG_W] = r5_is_int8 ?
              ((group_align_magnitude >> INT_GROUP_F) << INT_GLOBAL_F) :
              group_align_magnitude;
          end
        end else begin : g_base_fp_mag
          if (GLOBAL_MAG_W > GROUP_MAG_W) begin : g_pad_base_fp
            assign source_magnitude[group_index*GLOBAL_MAG_W+:GLOBAL_MAG_W] = {
              group_align_magnitude,
              {(GLOBAL_MAG_W - GROUP_MAG_W){1'b0}}
            };
          end else begin : g_exact_base_fp
            assign source_magnitude[group_index*GLOBAL_MAG_W+:GLOBAL_MAG_W] = group_align_magnitude;
          end
        end
      end else if (group_index < Q_LO) begin : g_qe
        // Mixed QE group (Q8E16): active on Q or E requests only
        wire qe_req_valid;
        assign qe_req_valid = req_fire & ((HAS_HETERO == 0) ? 1'b1 : (in_is_q | in_is_e));

        dp_group_qe #(
          .LOCAL_W  (LOCAL_W),
          .ANCHOR_W (ANCHOR_W)
        ) u_group_unit (
          .clock             (clock),
          .rst_n             (rst_n),
          .in_valid          (qe_req_valid),
          .in_datatype       (in_a_datatype),
          .in_a              (in_a[group_index*`DP_LANES*`DP_LANE_W+:`DP_LANES*`DP_LANE_W]),
          .in_b              (in_b[group_index*`DP_LANES*`DP_LANE_W+:`DP_LANES*`DP_LANE_W]),
          .in_scale_a        (in_scale_a[group_index*`DP_SCALE_W+:`DP_SCALE_W]),
          .in_scale_b        (in_scale_b[group_index*`DP_SCALE_W+:`DP_SCALE_W]),
          .in_scale_datatype (in_scale_a_datatype),
          .in_e1_a           (in_hif4_e1_a[group_index*4+:4]),
          .in_e1_b           (in_hif4_e1_b[group_index*4+:4]),
          .in_e2_a           (in_hif4_e2_a[group_index*2+:2]),
          .in_e2_b           (in_hif4_e2_b[group_index*2+:2]),
          .out_valid         (group_top_valid),
          .out_negative      (group_align_negative),
          .out_magnitude     (group_align_magnitude),
          .out_anchor        (group_align_anchor),
          .out_compare_exp   (group_align_compare_exp),
          .out_special       (group_align_special)
        );

        assign s5_source_active[group_index] = (HAS_HETERO == 0) ? 1'b1 : (|r5_qe_class);
        assign s6_source_active[group_index] = (HAS_HETERO == 0) ? 1'b1 : (|r6_qe_class);

        if (GLOBAL_MAG_W > GROUP_MAG_W) begin : g_pad_qe_mag
          assign source_magnitude[group_index*GLOBAL_MAG_W+:GLOBAL_MAG_W] = {
            group_align_magnitude,
            {(GLOBAL_MAG_W - GROUP_MAG_W){1'b0}}
          };
        end else begin : g_exact_qe_mag
          assign source_magnitude[group_index*GLOBAL_MAG_W+:GLOBAL_MAG_W] = group_align_magnitude;
        end
      end else if (group_index < E_LO) begin : g_q
        // Dedicated Q group (Q8): active on Q requests only; no HiF4 metadata ports
        wire q_req_valid;
        assign q_req_valid = req_fire & ((HAS_HETERO == 0) ? 1'b1 : in_is_q);

        dp_group_q #(
          .LOCAL_W  (LOCAL_W),
          .ANCHOR_W (ANCHOR_W)
        ) u_group_unit (
          .clock           (clock),
          .rst_n           (rst_n),
          .in_valid        (q_req_valid),
          .in_datatype     (in_a_datatype),
          .in_a            (in_a[group_index*`DP_LANES*`DP_LANE_W+:`DP_LANES*`DP_LANE_W]),
          .in_b            (in_b[group_index*`DP_LANES*`DP_LANE_W+:`DP_LANES*`DP_LANE_W]),
          .in_scale_a      (in_scale_a[group_index*`DP_SCALE_W+:`DP_SCALE_W]),
          .in_scale_b      (in_scale_b[group_index*`DP_SCALE_W+:`DP_SCALE_W]),
          .out_valid       (group_top_valid),
          .out_negative    (group_align_negative),
          .out_magnitude   (group_align_magnitude),
          .out_anchor      (group_align_anchor),
          .out_compare_exp (group_align_compare_exp),
          .out_special     (group_align_special)
        );

        assign s5_source_active[group_index] = (HAS_HETERO == 0) ? 1'b1 : r5_qe_class[1];
        assign s6_source_active[group_index] = (HAS_HETERO == 0) ? 1'b1 : r6_qe_class[1];

        if (GLOBAL_MAG_W > GROUP_MAG_W) begin : g_pad_q_mag
          assign source_magnitude[group_index*GLOBAL_MAG_W+:GLOBAL_MAG_W] = {
            group_align_magnitude,
            {(GLOBAL_MAG_W - GROUP_MAG_W){1'b0}}
          };
        end else begin : g_exact_q_mag
          assign source_magnitude[group_index*GLOBAL_MAG_W+:GLOBAL_MAG_W] = group_align_magnitude;
        end
      end else begin : g_e
        // Dedicated E group (E16): active on E requests only; compact HiF4 slot skips Q groups
        localparam integer HIF4_SLOT = group_index - NUM_Q_GROUPS;
        wire e_req_valid;
        assign e_req_valid = req_fire & ((HAS_HETERO == 0) ? 1'b1 : in_is_e);

        dp_group_e #(
          .LOCAL_W  (LOCAL_W),
          .ANCHOR_W (ANCHOR_W)
        ) u_group_unit (
          .clock             (clock),
          .rst_n             (rst_n),
          .in_valid          (e_req_valid),
          .in_datatype       (in_a_datatype),
          .in_a              (in_a[group_index*`DP_LANES*`DP_LANE_W+:`DP_LANES*`DP_LANE_W]),
          .in_b              (in_b[group_index*`DP_LANES*`DP_LANE_W+:`DP_LANES*`DP_LANE_W]),
          .in_scale_a        (in_scale_a[group_index*`DP_SCALE_W+:`DP_SCALE_W]),
          .in_scale_b        (in_scale_b[group_index*`DP_SCALE_W+:`DP_SCALE_W]),
          .in_scale_datatype (in_scale_a_datatype),
          .in_e1_a           (in_hif4_e1_a[HIF4_SLOT*4+:4]),
          .in_e1_b           (in_hif4_e1_b[HIF4_SLOT*4+:4]),
          .in_e2_a           (in_hif4_e2_a[HIF4_SLOT*2+:2]),
          .in_e2_b           (in_hif4_e2_b[HIF4_SLOT*2+:2]),
          .out_valid         (group_top_valid),
          .out_negative      (group_align_negative),
          .out_magnitude     (group_align_magnitude),
          .out_anchor        (group_align_anchor),
          .out_compare_exp   (group_align_compare_exp),
          .out_special       (group_align_special)
        );

        assign s5_source_active[group_index] = (HAS_HETERO == 0) ? 1'b1 : r5_qe_class[0];
        assign s6_source_active[group_index] = (HAS_HETERO == 0) ? 1'b1 : r6_qe_class[0];

        if (GLOBAL_MAG_W > GROUP_MAG_W) begin : g_pad_e_mag
          assign source_magnitude[group_index*GLOBAL_MAG_W+:GLOBAL_MAG_W] = {
            group_align_magnitude,
            {(GLOBAL_MAG_W - GROUP_MAG_W){1'b0}}
          };
        end else begin : g_exact_e_mag
          assign source_magnitude[group_index*GLOBAL_MAG_W+:GLOBAL_MAG_W] = group_align_magnitude;
        end
      end

      if (group_index >= QE_LO) begin : g_extension_activity
        assign source_finite_nonzero[group_index] = (|source_magnitude[group_index*GLOBAL_MAG_W+:GLOBAL_MAG_W]) &
                                                   (~|group_align_special);
      end

      assign source_negative[group_index]                             = group_align_negative;
      assign source_anchor[group_index*ANCHOR_W+:ANCHOR_W]            = group_align_anchor;
      assign source_compare_exp[group_index*ANCHOR_W+:ANCHOR_W]       = group_align_compare_exp;
      assign source_special[group_index*`DP_SPECIAL_W+:`DP_SPECIAL_W] = group_align_special;
    end
  endgenerate

  // ==== Stage 5: Accumulator C Unpack (FP32) & Direct Two's-Complement Bypass (INT32) ====
  wire                            c_negative_d;
  wire [          `DP_FP32_W-1:0] c_magnitude_d;
  wire signed [     ANCHOR_W-1:0] c_anchor_d;
  wire [$clog2(`DP_FP32_W+1)-1:0] c_z_unused;
  wire [       `DP_SPECIAL_W-1:0] c_special_d;

  wire                            r5_c_negative;
  wire                            r5_c_finite_nonzero;
  wire [          `DP_FP32_M-1:0] r5_c_mag24;
  wire signed [     ANCHOR_W-1:0] r5_c_anchor;
  wire [       `DP_SPECIAL_W-1:0] r5_c_special;
  wire [          `DP_FP32_W-1:0] r5_c_int;
  wire                            r5_c_fp_en;

  dp_c_unpack #(
    .DETECT_LEADING_ZERO (0),
    .ANCHOR_W            (ANCHOR_W)
  ) u_c_unpack (
    .in_data       (r4_c_raw),
    .in_datatype   (r4_is_int8),
    .out_negative  (c_negative_d),
    .out_magnitude (c_magnitude_d),
    .out_anchor    (c_anchor_d),
    .out_z         (c_z_unused),
    .out_special   (c_special_d)
  );

  assign r5_c_fp_en = rst_n & r4_valid & ~r4_is_int8;

  dp_lib_DFFRU #(.WIDTH(2))
  ff_s4_s5_ctrl (.clock(clock), .rst_n(rst_n), .in_d({r4_valid, r4_last}), .out_q({r5_valid, r5_last}));
  // FP32 C stores only 24 significant bits (dropping 8 constant-zero LSBs) and is gated off in INT8
  dp_lib_DFFE #(.WIDTH(2 + `DP_FP32_M + ANCHOR_W + `DP_SPECIAL_W))
  ff_s4_s5_c_fp_meta (.clock(clock), .in_en(r5_c_fp_en), .in_d({c_negative_d, ((|c_magnitude_d) & (~|c_special_d)), c_magnitude_d[`DP_FP32_W-1-:`DP_FP32_M], c_anchor_d, c_special_d}), .out_q({r5_c_negative, r5_c_finite_nonzero, r5_c_mag24, r5_c_anchor, r5_c_special}));

  generate
    if (ALLOW_INT8 != 0) begin : g_c_int_s5
      // INT32 C bypasses directly in two's complement (eliminating two 32-bit complementers)
      dp_lib_DFFE #(.WIDTH(`DP_FP32_W))
      ff_s4_s5_c_int (.clock(clock), .in_en(rst_n & r4_valid & r4_is_int8), .in_d(r4_c_raw), .out_q(r5_c_int));
    end else begin : g_no_c_int_s5
      assign r5_c_int = {`DP_FP32_W{1'b0}};
    end
  endgenerate

  assign source_magnitude[TOTAL_GROUPS*GLOBAL_MAG_W+:GLOBAL_MAG_W] = {r5_c_mag24, {(GLOBAL_MAG_W - `DP_FP32_M){1'b0}}};
  assign source_negative[TOTAL_GROUPS]                             = r5_c_negative;
  assign source_anchor[TOTAL_GROUPS*ANCHOR_W+:ANCHOR_W]            = r5_c_anchor;
  assign source_compare_exp[TOTAL_GROUPS*ANCHOR_W+:ANCHOR_W]       = r5_c_anchor;
  assign source_special[TOTAL_GROUPS*`DP_SPECIAL_W+:`DP_SPECIAL_W] = r5_c_special;
  assign source_finite_nonzero[TOTAL_GROUPS]                       = r5_c_finite_nonzero;
  assign s5_source_active[TOTAL_GROUPS]                            = 1'b1;
  assign s6_source_active[TOTAL_GROUPS]                            = 1'b1;

  // ==== Stage 6: Global Alignment (Participation-Masked MAX, One-Way C Shift, Delayed Negate) ====
  wire [      N*GLOBAL_W-1:0] leaves_d;
  wire [           CIN_W-1:0] cin_sum_d;
  wire signed [ ANCHOR_W-1:0] common_d;
  wire [   `DP_SPECIAL_W-1:0] special_d;

  wire [      N*GLOBAL_W-1:0] r6_leaves_raw;
  wire [      N*GLOBAL_W-1:0] r6_leaves;
  wire [           CIN_W-1:0] r6_cin_sum;
  wire signed [ ANCHOR_W-1:0] r6_common;
  wire [   `DP_SPECIAL_W-1:0] r6_special;
  wire                        r6_fp_en;

  dp_global_align #(
    .N            (N),
    .MAG_W        (GLOBAL_MAG_W),
    .ANCHOR_W     (ANCHOR_W),
    .INT_GLOBAL_F (INT_GLOBAL_F)
  ) u_global_alignment (
    .in_integer        (r5_is_int8),
    .in_enable         (r5_valid),
    .in_source_active  (s5_source_active),
    .in_finite_nonzero (source_finite_nonzero),
    .in_magnitude      (source_magnitude),
    .in_anchor         (source_anchor),
    .in_compare_exp    (source_compare_exp),
    .in_negative       (source_negative),
    .in_special        (source_special),
    .in_c_int          (r5_c_int),
    .out_leaves        (leaves_d),
    .out_cin_sum       (cin_sum_d),
    .out_anchor        (common_d),
    .out_special       (special_d)
  );

  assign r6_fp_en = rst_n & r5_valid & ~r5_is_int8;

  dp_lib_DFFRU #(.WIDTH(2))
  ff_s5_s6_ctrl (.clock(clock), .rst_n(rst_n), .in_d({r5_valid, r5_last}), .out_q({r6_valid, r6_last}));
  dp_lib_DFFE #(.WIDTH(CIN_W))
  ff_s5_s6_cin_sum (.clock(clock), .in_en(rst_n & r5_valid), .in_d(cin_sum_d), .out_q(r6_cin_sum));
  dp_lib_DFFE #(.WIDTH(ANCHOR_W + `DP_SPECIAL_W))
  ff_s5_s6_fp_meta (.clock(clock), .in_en(r6_fp_en), .in_d({common_d, special_d}), .out_q({r6_common, r6_special}));

  // Per-source S6 leaf registers: inactive extension groups are clock-gated off and read-side zeroed
  genvar src_index;
  generate
    for (src_index = 0; src_index < N; src_index = src_index + 1) begin : g_s6_leaf_ff
      dp_lib_DFFE #(.WIDTH(GLOBAL_W))
      ff_s5_s6_leaf (
        .clock (clock),
        .in_en (rst_n & r5_valid & s5_source_active[src_index]),
        .in_d  (leaves_d[src_index*GLOBAL_W+:GLOBAL_W]),
        .out_q (r6_leaves_raw[src_index*GLOBAL_W+:GLOBAL_W])
      );
      assign r6_leaves[src_index*GLOBAL_W+:GLOBAL_W] = s6_source_active[src_index] ?
                                                       r6_leaves_raw[src_index*GLOBAL_W+:GLOBAL_W] :
                                                       {GLOBAL_W{1'b0}};
    end
  endgenerate

  // Optional narrow-window INT32 C bypass (only synthesized if ALLOW_INT8 != 0 and GLOBAL_W < 32)
  wire [`DP_FP32_W-1:0] r6_c_int_override;
  wire                  c_int_override_en;
  wire [     SUM_W-1:0] c_int_override_val;

  generate
    if ((ALLOW_INT8 != 0) && (GLOBAL_W < `DP_FP32_W)) begin : g_c_int_s6_bypass
      dp_lib_DFFE #(.WIDTH(`DP_FP32_W))
      ff_s5_s6_c_int (.clock(clock), .in_en(rst_n & r5_valid & r5_is_int8), .in_d(r5_c_int), .out_q(r6_c_int_override));
      assign c_int_override_en = r6_is_int8;
      if (SUM_W > `DP_FP32_W) begin : g_c_int_sext
        assign c_int_override_val = {{(SUM_W - `DP_FP32_W){r6_c_int_override[`DP_FP32_W-1]}}, r6_c_int_override};
      end else begin : g_c_int_exact32
        assign c_int_override_val = r6_c_int_override[SUM_W-1:0];
      end
    end else begin : g_no_c_int_s6_bypass
      assign r6_c_int_override  = {`DP_FP32_W{1'b0}};
      assign c_int_override_en  = 1'b0;
      assign c_int_override_val = {SUM_W{1'b0}};
    end
  endgenerate

  // ==== Stage 7: Scalable Carry-Save SOP Reduction (2..18 Operands -> Unique CPA) ====
  wire signed [   SUM_W-1:0] sum_d;
  wire signed [   SUM_W-1:0] r7_sum;
  wire signed [ANCHOR_W-1:0] r7_common;
  wire                       r7_negative_zero;
  wire [  `DP_SPECIAL_W-1:0] r7_special;
  wire                       r7_fp_en;

  // A participating negative zero is the all-ones leaf before delayed +1 injection.
  wire [N-1:0] negative_zero_leaves;
  generate
    for (src_index = 0; src_index < N; src_index = src_index + 1) begin : g_negative_zero
      assign negative_zero_leaves[src_index] = ~s6_source_active[src_index] |
                                               (&r6_leaves_raw[src_index*GLOBAL_W+:GLOBAL_W]);
    end
  endgenerate

  dp_final_csa_sum #(
    .N       (N),
    .W       (GLOBAL_W),
    .USE_CIN (1)
  ) u_final_sop_tree (
    .in_values        (r6_leaves),
    .in_cin_sum       (r6_cin_sum),
    .in_c_override_en (c_int_override_en),
    .in_c_override    (c_int_override_val),
    .out_sum          (sum_d)
  );

  assign r7_fp_en = rst_n & r6_valid & ~r6_is_int8;

  dp_lib_DFFRU #(.WIDTH(2))
  ff_s6_s7_ctrl (.clock(clock), .rst_n(rst_n), .in_d({r6_valid, r6_last}), .out_q({r7_valid, r7_last}));
  dp_lib_DFFE #(.WIDTH(ANCHOR_W + 1 + `DP_SPECIAL_W))
  ff_s6_s7_fp_meta (.clock(clock), .in_en(r7_fp_en), .in_d({r6_common, (&negative_zero_leaves), r6_special}), .out_q({r7_common, r7_negative_zero, r7_special}));

  generate
    if ((ALLOW_INT8 != 0) && (INT_GLOBAL_F > 0)) begin : g_split_sum_ff
      dp_lib_DFFE #(.WIDTH(SUM_W - INT_GLOBAL_F))
      ff_s6_s7_sum_hi (.clock(clock), .in_en(rst_n & r6_valid), .in_d(sum_d[SUM_W-1:INT_GLOBAL_F]), .out_q(r7_sum[SUM_W-1:INT_GLOBAL_F]));
      dp_lib_DFFE #(.WIDTH(INT_GLOBAL_F))
      ff_s6_s7_sum_lo (.clock(clock), .in_en(r7_fp_en), .in_d(sum_d[INT_GLOBAL_F-1:0]), .out_q(r7_sum[INT_GLOBAL_F-1:0]));
    end else begin : g_full_sum_ff
      dp_lib_DFFE #(.WIDTH(SUM_W))
      ff_s6_s7_sum (.clock(clock), .in_en(rst_n & r6_valid), .in_d(sum_d), .out_q(r7_sum));
    end
  endgenerate

  // ==== Stage 8: Complete FP32 Normalizer / RNE Rounder / Special Packer & Optional INT32 Output ====
  wire [     `DP_FP32_W-1:0] fp32_result;
  wire [     `DP_FP32_W-1:0] result_s8_d;

  dp_fp32_round #(
    .SUM_W        (SUM_W),
    .ANCHOR_W     (ANCHOR_W),
    .GLOBAL_MAG_W (GLOBAL_MAG_W)
  ) u_fp32_output (
    .in_sum           (r7_sum),
    .in_anchor        (r7_common),
    .in_negative_zero (r7_negative_zero),
    .in_special       (r7_special),
    .out_bits         (fp32_result)
  );

  assign result_s8_d = ((ALLOW_INT8 != 0) & r7_is_int8) ?
                       r7_sum[INT_GLOBAL_F+:`DP_FP32_W] :
                       fp32_result;

  dp_lib_DFFRU #(.WIDTH(2))
  ff_s7_s8_ctrl (.clock(clock), .rst_n(rst_n), .in_d({r7_valid, r7_last}), .out_q({r8_valid, r8_last}));
  dp_lib_DFFE #(.WIDTH(`DP_FP32_W))
  ff_s7_s8_out_d (.clock(clock), .in_en(rst_n & r7_valid), .in_d(result_s8_d), .out_q(out_d));

  // synthesis translate_off
  initial begin
    if ((K_FP16 < 0) || (NUM_BASE_GROUPS < 0) || (NUM_QE_GROUPS < 0) || (NUM_Q_GROUPS < 0) || (NUM_E_GROUPS < 0)) begin
      $display("FAIL: %s", "group counts must be non-negative");
      $finish;
    end
    if ((TOTAL_GROUPS < 1) || (TOTAL_GROUPS > 16)) begin
      $display("FAIL: %s", "TOTAL_GROUPS must be in 1..16");
      $finish;
    end
    if (LOCAL_W < `DP_MIN_LOCAL_W) begin
      $display("FAIL: %s", "LOCAL_W requires at least F22 (LOCAL_W >= 24)");
      $finish;
    end
    if ((GLOBAL_MAG_W < GROUP_MAG_W) || (GLOBAL_MAG_W < `DP_FP32_M) || (SUM_W < `DP_FP32_W)) begin
      $display("FAIL: %s", "global window is smaller than source, FP32 M24, or 32-bit CSA sum");
      $finish;
    end
  end
  // synthesis translate_on

endmodule
