`include "dp_defs.vh"

// Stage 6 combinational global alignment across N sources (TOTAL_GROUPS + accumulator C).
// Supports heterogeneous mixed-ratio DPs via explicit per-source participation mask in_source_active:
// inactive extension groups are masked out of E_max, special flags, negative-zero reduction, leaves,
// and delayed +1 carries.
// All sources supply S5-precomputed compare_exp; C (source N-1) uses a one-way 24-bit right shifter.
// Negative sources emit 1-level XOR ones' complement leaves + out_cin_sum absorbed in S7 CSA.
// Precision          | Mag S | Leaf S | I  | F
// ------------------ | ----- | ------ | -- | --------
// All floating modes | 0     | 1      | 1  | MAG_W-1
// INT8 + INT32       | 0     | 1      | 32 | MAG_W-32
module dp_global_align #(
  parameter integer N            = 5,
  parameter integer MAG_W        = 36,
  parameter integer ANCHOR_W     = 10,
  parameter integer INT_GLOBAL_F = (MAG_W >= `DP_FP32_W) ? (MAG_W - `DP_FP32_W) : 0,
  parameter integer CIN_W        = $clog2(N + 1)
) (
  input  wire                        in_integer,
  input  wire                        in_enable,
  input  wire [               N-1:0] in_source_active,
  input  wire [               N-1:0] in_finite_nonzero,
  input  wire [         N*MAG_W-1:0] in_magnitude,
  input  wire [      N*ANCHOR_W-1:0] in_anchor,
  input  wire [      N*ANCHOR_W-1:0] in_compare_exp,
  input  wire [               N-1:0] in_negative,
  input  wire [N*`DP_SPECIAL_W-1:0]  in_special,
  input  wire [     `DP_FP32_W-1:0]  in_c_int,
  output wire [     N*(MAG_W+1)-1:0] out_leaves,
  output wire [           CIN_W-1:0] out_cin_sum,
  output wire signed [ ANCHOR_W-1:0] out_anchor,
  output wire [   `DP_SPECIAL_W-1:0] out_special
);

  `include "dp_functions.vh"

  localparam integer LEAF_W = MAG_W + 1;
  localparam integer NET_W  = ANCHOR_W + 1;
  localparam integer C_IN_W = (MAG_W < `DP_FP32_M) ? MAG_W : `DP_FP32_M;

  // 1. Reduce 2-bit special-value codes via bitwise OR across participating sources only
  //    2'b00 = finite, 2'b01 = +Inf, 2'b10 = -Inf, 2'b11 = NaN ((+Inf)|(-Inf) = NaN).
  wire [N-1:0] positive_inf_sources;
  wire [N-1:0] negative_inf_sources;

  genvar source_index;
  generate
    for (source_index = 0; source_index < N; source_index = source_index + 1) begin : g_special_reduce
      assign positive_inf_sources[source_index] = in_source_active[source_index] & in_special[source_index*`DP_SPECIAL_W];
      assign negative_inf_sources[source_index] = in_source_active[source_index] & in_special[source_index*`DP_SPECIAL_W + 1];
    end
  endgenerate

  assign out_special = {|negative_inf_sources, |positive_inf_sources};

  // 2. Select common E_max across all participating finite non-zero floating-point sources
  wire [N-1:0] source_active;
  wire [N-1:0] negate_cin;
  wire [N-1:0] anchor_select;

  generate
    if (N <= 5) begin : g_parallel_max
      dp_max_select #(.N(N), .W(ANCHOR_W)) u_global_anchor_max (
        .in_values  (in_compare_exp),
        .in_active  (source_active),
        .out_select (anchor_select)
      );

      dp_lib_onehot_mux #(.N(N), .W(ANCHOR_W)) u_global_anchor_value (
        .in_select (anchor_select),
        .in_data   (in_compare_exp),
        .out_data  (out_anchor)
      );
    end else begin : g_tree_max
      wire any_active;

      assign anchor_select = {N{1'b0}};

      dp_max_tree #(.N(N), .W(ANCHOR_W)) u_global_anchor_max (
        .in_values  (in_compare_exp),
        .in_active  (source_active),
        .out_max    (out_anchor),
        .out_active (any_active)
      );
    end
  endgenerate

  // 3. Per-source shift delta, alignment shifter, and delayed ones'-complement sign restoration
  generate
    for (source_index = 0; source_index < N; source_index = source_index + 1) begin : g_source
      wire signed [ANCHOR_W-1:0] raw_anchor;
      wire [          MAG_W-1:0] magnitude;
      wire [          MAG_W-1:0] isolated_magnitude;
      wire [          MAG_W-1:0] shifted_magnitude;
      wire [          MAG_W-1:0] result_magnitude;
      wire                       eff_negative;
      wire [         LEAF_W-1:0] positive_leaf;
      wire [         LEAF_W-1:0] signed_leaf;

      assign raw_anchor                  = in_anchor[source_index*ANCHOR_W+:ANCHOR_W];
      assign magnitude                   = in_magnitude[source_index*MAG_W+:MAG_W];
      assign source_active[source_index] = in_enable & in_source_active[source_index] &
                                           ~in_integer & in_finite_nonzero[source_index];
      assign isolated_magnitude          = source_active[source_index] ? magnitude : {MAG_W{1'b0}};

      // Source N-1 (C) is already MSB-aligned (leading zeros = 0), so E_max >= raw_anchor always holds
      // and C only ever needs a one-way right shift over its 24 significant MSB bits.
      if (N <= 5) begin : g_parallel_delta
        localparam integer CONTROL_W = NET_W + 1;
        wire [N*CONTROL_W-1:0] candidate_controls;
        wire [NET_W-1:0]      shift_amount;
        wire                  shift_left;

        // Compute candidate deltas in parallel with the exponent comparisons.
        genvar candidate_index;
        for (candidate_index = 0; candidate_index < N; candidate_index = candidate_index + 1) begin : g_candidate
          wire signed [ANCHOR_W-1:0] candidate_anchor;
          wire signed [NET_W-1:0]    right_delta;

          assign candidate_anchor = in_compare_exp[candidate_index*ANCHOR_W+:ANCHOR_W];
          assign right_delta      = candidate_anchor - raw_anchor;

          if (source_index == N - 1) begin : g_c_delta
            assign candidate_controls[candidate_index*CONTROL_W+:CONTROL_W] = {1'b0, right_delta};
          end else begin : g_group_delta
            wire signed [NET_W-1:0] left_delta;
            wire                    candidate_left;

            assign left_delta     = raw_anchor - candidate_anchor;
            assign candidate_left = right_delta[NET_W-1];
            assign candidate_controls[candidate_index*CONTROL_W+:CONTROL_W] =
              {candidate_left, candidate_left ? left_delta : right_delta};
          end
        end

        dp_lib_onehot_mux #(.N(N), .W(CONTROL_W)) u_shift_control (
          .in_select (anchor_select),
          .in_data   (candidate_controls),
          .out_data  ({shift_left, shift_amount})
        );

        if (source_index == N - 1) begin : g_c_shift
          dp_rtz_shift #(.W(MAG_W), .SHIFT_W(NET_W), .IN_W(C_IN_W)) u_right_shift (
            .in_magnitude  (isolated_magnitude[MAG_W-1-:C_IN_W]),
            .in_shift      (shift_amount),
            .out_magnitude (shifted_magnitude)
          );
        end else begin : g_group_shift
          wire [MAG_W-1:0] shift_input;
          wire [MAG_W-1:0] shift_output;

          genvar bit_index;
          for (bit_index = 0; bit_index < MAG_W; bit_index = bit_index + 1) begin : g_reverse
            assign shift_input[bit_index]       = shift_left ? isolated_magnitude[MAG_W-1-bit_index] : isolated_magnitude[bit_index];
            assign shifted_magnitude[bit_index] = shift_left ? shift_output[MAG_W-1-bit_index] : shift_output[bit_index];
          end

          dp_rtz_shift #(.W(MAG_W), .SHIFT_W(NET_W)) u_right_shift (
            .in_magnitude  (shift_input),
            .in_shift      (shift_amount),
            .out_magnitude (shift_output)
          );
        end
      end else if (source_index == (N - 1)) begin : g_c_oneway_shift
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
      // Ones' complement removes the (MAG_W+1)-bit carry chain from S6; +1 is absorbed in S7 CSA.
      assign signed_leaf      = eff_negative ? ~positive_leaf : positive_leaf;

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
        assign negate_cin[source_index]                = ~in_integer & eff_negative;
      end else begin : g_group_leaf
        assign out_leaves[source_index*LEAF_W+:LEAF_W] = signed_leaf;
        assign negate_cin[source_index]                = eff_negative;
      end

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

  assign out_cin_sum = cin_partial[N];

endmodule
