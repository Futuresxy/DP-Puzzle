`include "dp_defs.vh"

// Stage 6 combinational global alignment across N sources (TOTAL_GROUPS + accumulator C).
// Supports heterogeneous mixed-ratio DPs via explicit per-source participation mask in_source_active:
// inactive extension groups are masked out of E_max, special flags, negative-zero reduction, leaves,
// and delayed +1 carries.
// When PRECOMPUTED_EXPONENT=1, C (source N-1) uses a one-way 24-bit right shifter.
// When DELAYED_NEGATE=1, negative sources emit 1-level XOR ones' complement + out_cin_sum for S7 CSA.
// Precision          | Mag S | Leaf S | I  | F
// ------------------ | ----- | ------ | -- | --------
// All floating modes | 0     | 1      | 1  | MAG_W-1
// INT8 + INT32       | 0     | 1      | 32 | MAG_W-32
module dp_global_align #(
  parameter integer PRECOMPUTED_EXPONENT = 0, // 1 uses S5 registered compare_exp and one-way C shift
  parameter integer DELAYED_NEGATE       = 0, // 1 emits ones' complement leaves + out_cin_sum for S7 CSA
  parameter integer N                    = 5,
  parameter integer MAG_W                = 36,
  parameter integer ANCHOR_W             = 10,
  parameter integer Z_W                  = $clog2(MAG_W + 1),
  parameter integer INT_GLOBAL_F         = (MAG_W >= `DP_FP32_W) ? (MAG_W - `DP_FP32_W) : 0,
  parameter integer CIN_W                = $clog2(N + 1)
) (
  input  wire                        in_integer,
  input  wire                        in_enable,
  input  wire [               N-1:0] in_source_active,
  input  wire [         N*MAG_W-1:0] in_magnitude,
  input  wire [      N*ANCHOR_W-1:0] in_anchor,
  input  wire [      N*ANCHOR_W-1:0] in_compare_exp,
  input  wire [           N*Z_W-1:0] in_z,
  input  wire [               N-1:0] in_negative,
  input  wire [N*`DP_SPECIAL_W-1:0]  in_special,
  input  wire [     `DP_FP32_W-1:0]  in_c_int,
  output wire [     N*(MAG_W+1)-1:0] out_leaves,
  output wire [           CIN_W-1:0] out_cin_sum,
  output wire signed [ ANCHOR_W-1:0] out_anchor,
  output wire                        out_negative_zero,
  output wire [   `DP_SPECIAL_W-1:0] out_special
);

  `include "dp_functions.vh"

  localparam integer LEAF_W = MAG_W + 1;
  localparam integer NET_W  = ANCHOR_W + 1;
  localparam integer C_IN_W = (MAG_W < `DP_FP32_M) ? MAG_W : `DP_FP32_M;

  // 1. Reduce special-value flags across participating sources only
  wire [             N-1:0] nan_sources;
  wire [             N-1:0] invalid_sources;
  wire [             N-1:0] positive_inf_sources;
  wire [             N-1:0] negative_inf_sources;
  wire [ `DP_SPECIAL_W-1:0] special_comb;

  genvar source_index;
  generate
    for (source_index = 0; source_index < N; source_index = source_index + 1) begin : g_special_reduce
      assign nan_sources[source_index]          = in_source_active[source_index] & in_special[source_index*`DP_SPECIAL_W+`DP_SP_NAN];
      assign invalid_sources[source_index]      = in_source_active[source_index] & in_special[source_index*`DP_SPECIAL_W+`DP_SP_INVALID];
      assign positive_inf_sources[source_index] = in_source_active[source_index] & in_special[source_index*`DP_SPECIAL_W+`DP_SP_POS_INF];
      assign negative_inf_sources[source_index] = in_source_active[source_index] & in_special[source_index*`DP_SPECIAL_W+`DP_SP_NEG_INF];
    end
  endgenerate

  assign special_comb[`DP_SP_NAN]     = |nan_sources;
  assign special_comb[`DP_SP_POS_INF] = |positive_inf_sources;
  assign special_comb[`DP_SP_NEG_INF] = |negative_inf_sources;
  assign special_comb[`DP_SP_INVALID] = (|invalid_sources) | ((|positive_inf_sources) & (|negative_inf_sources));
  assign out_special                  = special_comb;

  // 2. Select common E_max across all participating finite non-zero floating-point sources
  wire [N*ANCHOR_W-1:0] compare_exponents;
  wire [         N-1:0] source_active;
  wire [         N-1:0] negative_zero;
  wire [         N-1:0] negate_cin;
  wire                  any_active;

  dp_max_tree #(
    .N (N),
    .W (ANCHOR_W)
  ) u_global_anchor_max (
    .in_values  (compare_exponents),
    .in_active  (source_active),
    .out_max    (out_anchor),
    .out_active (any_active)
  );

  // 3. Per-source shift delta, alignment shifter, and sign restoration
  generate
    for (source_index = 0; source_index < N; source_index = source_index + 1) begin : g_source
      wire signed [ANCHOR_W-1:0] raw_anchor;
      wire [            Z_W-1:0] leading;
      wire [          MAG_W-1:0] magnitude;
      wire [          MAG_W-1:0] isolated_magnitude;
      wire [          MAG_W-1:0] shifted_magnitude;
      wire [          MAG_W-1:0] result_magnitude;
      wire                       eff_negative;
      wire [         LEAF_W-1:0] positive_leaf;
      wire [         LEAF_W-1:0] signed_leaf;

      assign raw_anchor                  = in_anchor[source_index*ANCHOR_W+:ANCHOR_W];
      assign leading                     = in_z[source_index*Z_W+:Z_W];
      assign magnitude                   = in_magnitude[source_index*MAG_W+:MAG_W];
      assign source_active[source_index] = in_enable & in_source_active[source_index] & ~in_integer &
                                           (magnitude != 0) &
                                           (in_special[source_index*`DP_SPECIAL_W+:`DP_SPECIAL_W] == 0);
      assign compare_exponents[source_index*ANCHOR_W+:ANCHOR_W] =
        (PRECOMPUTED_EXPONENT != 0) ?
        in_compare_exp[source_index*ANCHOR_W+:ANCHOR_W] :
        (raw_anchor - $signed({{(ANCHOR_W - Z_W){1'b0}}, leading}));
      assign isolated_magnitude          = source_active[source_index] ? magnitude : {MAG_W{1'b0}};

      // Source N-1 (C) has c_z = 0 when PRECOMPUTED_EXPONENT=1, so E_max >= raw_anchor always holds
      // and C only ever needs a one-way right shift over its 24 significant MSB bits.
      if ((source_index == (N - 1)) && (PRECOMPUTED_EXPONENT != 0)) begin : g_c_oneway_shift
        wire [NET_W-1:0] c_right_shift;

        assign c_right_shift = $signed({out_anchor[ANCHOR_W-1], out_anchor}) -
                               $signed({raw_anchor[ANCHOR_W-1], raw_anchor});

        dp_rtz_shift #(
          .W       (MAG_W),
          .SHIFT_W (NET_W),
          .IN_W    (C_IN_W)
        ) u_c_right_shift (
          .in_magnitude  (isolated_magnitude[MAG_W-1-:C_IN_W]),
          .in_shift      (c_right_shift),
          .out_magnitude (shifted_magnitude)
        );
      end else begin : g_group_bidir_shift
        wire signed [NET_W-1:0] net_shift;

        assign net_shift = $signed({raw_anchor[ANCHOR_W-1], raw_anchor}) -
                           $signed({out_anchor[ANCHOR_W-1], out_anchor});

        dp_bidir_shift #(
          .W     (MAG_W),
          .NET_W (NET_W)
        ) u_global_align_shift (
          .in_magnitude  (isolated_magnitude),
          .in_net        (net_shift),
          .out_magnitude (shifted_magnitude)
        );
      end

      // Inactive sources force magnitude=0 and eff_negative=0 so leaf=0 and cin=0
      assign result_magnitude = ~in_source_active[source_index] ? {MAG_W{1'b0}} :
                                in_integer                      ? magnitude     :
                                                                  shifted_magnitude;
      assign eff_negative     = in_source_active[source_index] & in_negative[source_index];
      assign positive_leaf    = {1'b0, result_magnitude};

      if (DELAYED_NEGATE != 0) begin : g_ones_comp
        // Ones' complement removes the (MAG_W+1)-bit carry chain from S6; +1 is absorbed in S7 CSA.
        assign signed_leaf = eff_negative ? ~positive_leaf : positive_leaf;
      end else begin : g_twos_comp
        assign signed_leaf = eff_negative ? -$signed(positive_leaf) : $signed(positive_leaf);
      end

      if (source_index == (N - 1)) begin : g_c_leaf
        wire [LEAF_W-1:0] c_int_leaf;

        if (INT_GLOBAL_F > 0) begin : g_c_int_shifted
          assign c_int_leaf = {
            {(LEAF_W - `DP_FP32_W - INT_GLOBAL_F){in_c_int[`DP_FP32_W-1]}},
            in_c_int,
            {INT_GLOBAL_F{1'b0}}
          };
        end else if (LEAF_W > `DP_FP32_W) begin : g_c_int_sext
          assign c_int_leaf = {
            {(LEAF_W - `DP_FP32_W){in_c_int[`DP_FP32_W-1]}},
            in_c_int
          };
        end else begin : g_c_int_exact
          assign c_int_leaf = in_c_int[LEAF_W-1:0];
        end

        assign out_leaves[source_index*LEAF_W+:LEAF_W] = in_integer ? c_int_leaf : signed_leaf;
        assign negate_cin[source_index]                = (DELAYED_NEGATE != 0) ? (~in_integer & eff_negative) : 1'b0;
      end else begin : g_group_leaf
        assign out_leaves[source_index*LEAF_W+:LEAF_W] = signed_leaf;
        assign negate_cin[source_index]                = (DELAYED_NEGATE != 0) ? eff_negative : 1'b0;
      end

      // Inactive sources contribute neutral identity (1'b1) to the all-negative-zero AND reduction
      assign negative_zero[source_index] = ~in_source_active[source_index] |
                                           (in_negative[source_index] & (result_magnitude == 0));
    end
  endgenerate

  // 4. Popcount delayed +1 carries across all N sources
  wire [CIN_W-1:0] cin_partial [0:N];

  assign cin_partial[0] = {CIN_W{1'b0}};
  generate
    for (source_index = 0; source_index < N; source_index = source_index + 1) begin : g_cin_popcount
      assign cin_partial[source_index+1] = cin_partial[source_index] + {{(CIN_W - 1){1'b0}}, negate_cin[source_index]};
    end
  endgenerate

  assign out_cin_sum       = (DELAYED_NEGATE != 0) ? cin_partial[N] : {CIN_W{1'b0}};
  assign out_negative_zero = &negative_zero;

endmodule
