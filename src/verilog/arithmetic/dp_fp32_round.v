`include "dp_defs.vh"

// S8 FP32 normalizer and RNE packer. Normal and subnormal windows are formed
// in parallel. Subnormal alignment uses the fixed FP32 minimum-normal coordinate.
module dp_fp32_round #(
  parameter integer SUM_W        = 40,
  parameter integer ANCHOR_W     = 10,
  parameter integer GLOBAL_MAG_W = 36
) (
  input  wire signed [   SUM_W-1:0] in_sum,
  input  wire signed [ANCHOR_W-1:0] in_anchor,
  input  wire                       in_negative_zero,
  input  wire [  `DP_SPECIAL_W-1:0] in_special,
  output wire [     `DP_FP32_W-1:0] out_bits
);

  localparam integer COUNT_W      = $clog2(SUM_W + 1);
  localparam integer SHIFT_W      = $clog2(SUM_W);
  localparam integer EXP_W        = ANCHOR_W + 1;
  localparam integer MSB_OFFSET   = SUM_W - GLOBAL_MAG_W;
  localparam integer WIN_W        = `DP_FP32_M + 2;
  localparam integer STICKY_W     = SUM_W + 1;
  localparam integer SUB_SHIFT_W  = $clog2(STICKY_W);
  localparam integer BIASED_OFFSET_INT  = MSB_OFFSET + `DP_FP32_BIAS;
  localparam integer MIN_SHIFT_BASE_INT = `DP_FP32_MIN_E - MSB_OFFSET;
  localparam signed [EXP_W-1:0] BIASED_OFFSET  = BIASED_OFFSET_INT[EXP_W-1:0];
  localparam signed [EXP_W-1:0] MIN_SHIFT_BASE = MIN_SHIFT_BASE_INT[EXP_W-1:0];

  wire                     sign_value;
  wire [SUM_W-1:0]         magnitude;
  wire [COUNT_W-1:0]       leading;
  wire                     active;

  assign sign_value   = in_sum[SUM_W-1] | (~active & in_negative_zero);
  assign magnitude[0] = in_sum[0];

  // In -x a bit flips exactly when a lower bit is nonzero. Compute all prefixes in parallel.
  genvar bit_index;
  for (bit_index = 1; bit_index < SUM_W; bit_index = bit_index + 1) begin : g_abs_bit
    assign magnitude[bit_index] = in_sum[bit_index] ^
                                  (in_sum[SUM_W-1] & (|in_sum[bit_index-1:0]));
  end

  dp_lzd #(.W(SUM_W)) u_output_leading_detect (
    .in_magnitude (magnitude),
    .out_count    (leading),
    .out_active   (active)
  );

  wire [SUM_W-1:0]       norm_magnitude;
  wire signed [EXP_W-1:0] biased_base;
  wire signed [EXP_W-1:0] biased_exponent;
  wire                   is_normal;
  wire [WIN_W-1:0]       norm_window;

  assign norm_magnitude  = magnitude << leading[SHIFT_W-1:0];
  assign biased_base     = $signed({in_anchor[ANCHOR_W-1], in_anchor}) + BIASED_OFFSET;
  assign biased_exponent = biased_base - $signed({{(EXP_W-COUNT_W){1'b0}}, leading});
  assign is_normal       = (biased_exponent >= 1);
  assign norm_window     = {norm_magnitude[SUM_W-1-:`DP_FP32_M],
                            norm_magnitude[SUM_W-`DP_FP32_M-1],
                            (|norm_magnitude[SUM_W-`DP_FP32_M-2:0])};

  // Subnormal shift = MIN_EXP - (anchor + MSB_OFFSET), independent of the LZD.
  // A sticky bit below the original magnitude preserves bits lost by a right shift.
  wire signed [EXP_W-1:0] sub_right_amount;
  wire signed [EXP_W-1:0] sub_left_amount;
  wire [STICKY_W-1:0]     sub_input;
  wire [STICKY_W-1:0]     sub_left;
  wire [STICKY_W-1:0]     sub_magnitude;
  wire [WIN_W-1:0]        sub_window;
  wire [WIN_W-1:0]        round_window;

  assign sub_right_amount = MIN_SHIFT_BASE - $signed({in_anchor[ANCHOR_W-1], in_anchor});
  assign sub_left_amount  = $signed({in_anchor[ANCHOR_W-1], in_anchor}) - MIN_SHIFT_BASE;
  assign sub_input        = {magnitude, 1'b0};
  assign sub_left         = sub_input << sub_left_amount[SUB_SHIFT_W-1:0];

  genvar shift_index;
  for (shift_index = 0; shift_index < SUB_SHIFT_W; shift_index = shift_index + 1) begin : g_sub_shift
    localparam integer STEP = 1 << shift_index;
    wire [STICKY_W-1:0] shift_in;
    wire [STICKY_W-1:0] shift_out;

    if (shift_index == 0) begin : g_first
      assign shift_in = sub_input;
    end else begin : g_next
      assign shift_in = g_sub_shift[shift_index-1].shift_out;
    end

    if (STEP == STICKY_W - 1) begin : g_all_sticky
      assign shift_out = sub_right_amount[shift_index] ?
        {{(STICKY_W-1){1'b0}}, (|shift_in)} : shift_in;
    end else begin : g_keep_upper
      assign shift_out = sub_right_amount[shift_index] ?
        {{STEP{1'b0}}, shift_in[STICKY_W-1:STEP+1], (|shift_in[STEP:0])} : shift_in;
    end
  end

  assign sub_magnitude = sub_right_amount[EXP_W-1] ?
                         sub_left :
                         ((|(sub_right_amount >> SUB_SHIFT_W)) ?
                          {{(STICKY_W-1){1'b0}}, active} : g_sub_shift[SUB_SHIFT_W-1].shift_out);
  assign sub_window    = {sub_magnitude[STICKY_W-1-:`DP_FP32_M],
                          sub_magnitude[STICKY_W-`DP_FP32_M-1],
                          (|sub_magnitude[STICKY_W-`DP_FP32_M-2:0])};
  assign round_window  = is_normal ? norm_window : sub_window;

  wire [`DP_FP32_M-1:0] significand;
  wire [`DP_FP32_M-1:0] rounded;
  wire                  round_increment;
  wire                  normal_carry;
  wire [`DP_FP32_E-1:0] exponent_if_carry;
  wire [`DP_FP32_E-1:0] encoded_exponent;
  wire                  overflow;
  wire [`DP_FP32_W-1:0] magnitude_bits;
  wire [`DP_FP32_W-1:0] finite_result;

  assign significand       = round_window[WIN_W-1:2];
  assign round_increment   = round_window[1] & (round_window[0] | significand[0]);
  assign rounded[0]        = significand[0] ^ round_increment;
  assign normal_carry      = round_increment & (&significand);
  assign exponent_if_carry = biased_exponent[`DP_FP32_E-1:0] + 1'b1;
  assign encoded_exponent  = normal_carry ? exponent_if_carry : biased_exponent[`DP_FP32_E-1:0];
  assign overflow          = (biased_exponent >= 255) |
                             ((biased_exponent == 254) & normal_carry);

  for (bit_index = 1; bit_index < `DP_FP32_M; bit_index = bit_index + 1) begin : g_round_bit
    assign rounded[bit_index] = significand[bit_index] ^
                                (round_increment & (&significand[bit_index-1:0]));
  end

  // Subnormal rounding may carry into the exponent field, producing the minimum normal.
  assign magnitude_bits = is_normal ?
                          (overflow ? `DP_FP32_INF : {1'b0, encoded_exponent, rounded[`DP_FP32_F-1:0]}) :
                          {{(`DP_FP32_W-`DP_FP32_M){1'b0}}, rounded};
  assign finite_result  = {sign_value, {(`DP_FP32_W-1){1'b0}}} |
                          (active ? magnitude_bits : {`DP_FP32_W{1'b0}});

  assign out_bits = (in_special == `DP_SP_NAN)     ? `DP_FP32_QNAN :
                    (in_special == `DP_SP_POS_INF) ? `DP_FP32_INF :
                    (in_special == `DP_SP_NEG_INF) ? (`DP_FP32_INF | {1'b1, {(`DP_FP32_W-1){1'b0}}}) :
                                                     finite_result;
endmodule
