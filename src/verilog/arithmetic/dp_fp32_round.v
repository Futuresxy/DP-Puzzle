`include "dp_defs.vh"

// Stage 8 combinational SOP-to-FP32 normalizer, RNE rounder, and 2-bit special-value packer.
// Architecture:
//   1. Special-value isolation + sign-magnitude + LZD -> single unidirectional SUM_W-bit left normalizer.
//   2. Normal path slices {sig24, G, S} directly with zero comparators.
//   3. Subnormal path uses a compact 26-bit 5-stage sticky-preserving right barrel shifter.
//   4. Unified 25-bit RNE incrementer handles rounding, subnormal-to-normal promotion, and Inf overflow.
//   5. Final special-value override resolves 2-bit in_special (qNaN / +Inf / -Inf) directly into out_bits.
// Precision / signal | S | I                  | F
// ------------------ | - | ------------------ | --------------
// Input SOP (TC)     | 1 | SUM_W-GLOBAL_MAG_W | GLOBAL_MAG_W-1
// Rounded magnitude  | 0 | 1                  | 23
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

  `include "dp_functions.vh"

  localparam integer                    COUNT_W        = $clog2(SUM_W + 1);
  localparam integer                    NORM_SHIFT_W   = $clog2(SUM_W);
  localparam integer                    EXP_CALC_W     = ANCHOR_W + 1;
  localparam integer                    MSB_OFFSET_INT = SUM_W - GLOBAL_MAG_W;
  localparam signed [EXP_CALC_W-1:0]    MSB_OFFSET     = MSB_OFFSET_INT[EXP_CALC_W-1:0];
  localparam signed [EXP_CALC_W-1:0]    MIN_EXP        = `DP_FP32_MIN_E;
  localparam signed [EXP_CALC_W-1:0]    MAX_EXP        = `DP_FP32_MAX_E;
  localparam signed [EXP_CALC_W-1:0]    BIAS           = `DP_FP32_BIAS;
  localparam signed [EXP_CALC_W-1:0]    SUB_MAX_SHIFT  = 25;
  localparam integer                    WIN_W          = `DP_FP32_M + 2; // {sig24[23:0], G, S}

  // 1. Extract sign-magnitude (isolated on special values) and detect leading zeros
  wire               has_special;
  wire               sign_value;
  wire [  SUM_W-1:0] magnitude;
  wire [COUNT_W-1:0] leading;
  wire               active;

  assign has_special = |in_special;
  assign sign_value  = in_sum[SUM_W-1] | ((in_sum == 0) & in_negative_zero);
  assign magnitude   = has_special     ? {SUM_W{1'b0}} :
                       in_sum[SUM_W-1] ? -in_sum :
                                         in_sum;

  dp_lzd #(
    .W (SUM_W)
  ) u_output_leading_detect (
    .in_magnitude (magnitude),
    .out_count    (leading),
    .out_active   (active)
  );

  // 2. Single unidirectional left normalizer (places leading 1 at MSB) in parallel with exponent
  wire [           SUM_W-1:0] norm_magnitude;
  wire signed [EXP_CALC_W-1:0] exponent_value;
  wire                         is_normal;
  wire signed [EXP_CALC_W-1:0] subnormal_shift_full;
  wire                         subnormal_underflow;
  wire [                 4:0] subnormal_shift_amt;

  assign norm_magnitude       = magnitude << leading[NORM_SHIFT_W-1:0];
  assign exponent_value       = $signed({in_anchor[ANCHOR_W-1], in_anchor}) +
                                MSB_OFFSET -
                                $signed({{(EXP_CALC_W - COUNT_W){1'b0}}, leading});
  assign is_normal            = (exponent_value >= MIN_EXP);
  assign subnormal_shift_full = MIN_EXP - exponent_value;
  assign subnormal_underflow  = (subnormal_shift_full >= SUB_MAX_SHIFT);
  assign subnormal_shift_amt  = subnormal_shift_full[4:0];

  // 3. Extract 26-bit {sig24, G, S} window; subnormals apply compact sticky-preserving right shift
  wire [WIN_W-1:0] norm_window;
  wire [WIN_W-1:0] sub_stage1;
  wire [WIN_W-1:0] sub_stage2;
  wire [WIN_W-1:0] sub_stage3;
  wire [WIN_W-1:0] sub_stage4;
  wire [WIN_W-1:0] sub_stage5;
  wire [WIN_W-1:0] subnormal_window;
  wire [WIN_W-1:0] round_window;

  assign norm_window      = {
    norm_magnitude[SUM_W-1-:`DP_FP32_M], //24
    norm_magnitude[SUM_W-`DP_FP32_M-1], //G
    (|norm_magnitude[SUM_W-`DP_FP32_M-2:0]) //S
  };
  assign sub_stage1       = subnormal_shift_amt[0] ?
                            {1'b0,  norm_window[WIN_W-1:2],  (|norm_window[1:0])}  : norm_window;
  assign sub_stage2       = subnormal_shift_amt[1] ?
                            {2'b0,  sub_stage1[WIN_W-1:3],   (|sub_stage1[2:0])}   : sub_stage1;
  assign sub_stage3       = subnormal_shift_amt[2] ?
                            {4'b0,  sub_stage2[WIN_W-1:5],   (|sub_stage2[4:0])}   : sub_stage2;
  assign sub_stage4       = subnormal_shift_amt[3] ?
                            {8'b0,  sub_stage3[WIN_W-1:9],   (|sub_stage3[8:0])}   : sub_stage3;
  assign sub_stage5       = subnormal_shift_amt[4] ?
                            {16'b0, sub_stage4[WIN_W-1:17],  (|sub_stage4[16:0])}  : sub_stage4;
  assign subnormal_window = subnormal_underflow ? {{(WIN_W - 1){1'b0}}, (|norm_window)} : sub_stage5;
  assign round_window     = is_normal ? norm_window : subnormal_window;

  // 4. Unified 25-bit RNE rounding incrementer, carry adjustment, overflow clamp, and FP32 packing
  wire [      `DP_FP32_M-1:0] significand_pre;
  wire                        guard_bit;
  wire                        sticky_bit;
  wire                        round_increment;
  wire [        `DP_FP32_M:0] significand_rounded;
  wire                        normal_carry;
  wire signed [EXP_CALC_W-1:0] exponent_after_carry;
  wire signed [EXP_CALC_W-1:0] biased_exponent;
  wire [      `DP_FP32_W-1:0] finite_bits;
  wire [      `DP_FP32_W-1:0] finite_result;

  assign significand_pre      = round_window[WIN_W-1:2];
  assign guard_bit            = round_window[1];
  assign sticky_bit           = round_window[0];
  assign round_increment      = guard_bit & (sticky_bit | significand_pre[0]);
  assign significand_rounded  = {1'b0, significand_pre} + {{`DP_FP32_M{1'b0}}, round_increment};
  assign normal_carry         = is_normal & significand_rounded[`DP_FP32_M];
  assign exponent_after_carry = exponent_value + {{(EXP_CALC_W - 1){1'b0}}, normal_carry};
  assign biased_exponent      = exponent_after_carry + BIAS;
  assign finite_bits          = is_normal ?
                                ((exponent_after_carry > MAX_EXP) ?
                                 `DP_FP32_INF :
                                 {1'b0, biased_exponent[`DP_FP32_E-1:0],
                                  normal_carry ? {`DP_FP32_F{1'b0}} : significand_rounded[`DP_FP32_F-1:0]}) :
                                {{(`DP_FP32_W - `DP_FP32_M){1'b0}}, significand_rounded[`DP_FP32_M-1:0]};
  assign finite_result        = {sign_value, {(`DP_FP32_W - 1){1'b0}}} |
                                (active ? finite_bits : {`DP_FP32_W{1'b0}});

  // 5. Final IEEE-754 special-value resolution (2'b11=qNaN, 2'b01=+Inf, 2'b10=-Inf, 2'b00=finite)
  assign out_bits             = (in_special == `DP_SP_NAN)     ? `DP_FP32_QNAN :
                                (in_special == `DP_SP_POS_INF) ? `DP_FP32_INF :
                                (in_special == `DP_SP_NEG_INF) ? (`DP_FP32_INF | {1'b1, {(`DP_FP32_W - 1){1'b0}}}) :
                                                                 finite_result;

endmodule
