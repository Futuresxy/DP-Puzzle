`include "dp_defs.vh"

// Reusable quad-multiplier unit (HH 8x8, HL 8x4, LH 4x8, LL 4x4) for one 16-bit M16 atom pair.
// Minimizes operand-reuse muxes via flat one-hot slicing and isolates unused multipliers to zero.
// Uses zero-overlap bit concatenation and shares one 12-bit adder between TF32/FP16 cross-terms
// and INT8 odd products (plus one 18-bit adder for TF32/FP16 recombination).
module dp_mul_unit (
  // Pre-decoded mutually exclusive format enables (in_en_th already masks TF32 on bank 1)
  input  wire                  in_en_th,
  input  wire                  in_en_bf16,
  input  wire                  in_en_int8,
  input  wire                  in_en_q,
  input  wire                  in_en_e,

  // Compact M16 mantissa atoms for operands A and B
  input  wire [`DP_HALF_W-1:0] in_a_atom,
  input  wire [`DP_HALF_W-1:0] in_b_atom,

  // Compact zero-waste bank outputs (p0: 22b, p1: 15b [max INT8 128*128=16384], p2/p3: 8b E-only)
  output wire [`DP_PRODUCT_W-1:0]       out_p0,
  output wire [`DP_INT_PRODUCT_W-2:0]   out_p1,
  output wire [2*`DP_MUL_LO-1:0]        out_p2,
  output wire [2*`DP_MUL_LO-1:0]        out_p3
);

  // 1. Flat operand isolation for HH (8x8), HL (8x4), LH (4x8), and LL (4x4)
  wire                  hh_use_hi4;
  wire                  hh_use_lo4;
  wire                  ll_active;
  wire [`DP_MUL_HI-1:0] hh_a;
  wire [`DP_MUL_HI-1:0] hh_b;
  wire [`DP_MUL_HI-1:0] hl_a;
  wire [`DP_MUL_LO-1:0] hl_b;
  wire [`DP_MUL_LO-1:0] lh_a;
  wire [`DP_MUL_HI-1:0] lh_b;
  wire [`DP_MUL_LO-1:0] ll_a;
  wire [`DP_MUL_LO-1:0] ll_b;

  assign hh_use_hi4 = in_en_bf16 | in_en_int8;
  assign hh_use_lo4 = hh_use_hi4 | in_en_e;
  assign ll_active  = in_en_th | in_en_q;

  // HH: BF16/INT8 share [7:0], E uses [3:0], TF32/FP16 uses [10:4] (Q isolates HH to 0)
  assign hh_a = in_en_th ? {1'b0, in_a_atom[10:4]} :
                           {(hh_use_hi4 ? in_a_atom[7:4] : 4'd0), (hh_use_lo4 ? in_a_atom[3:0] : 4'd0)};
  assign hh_b = in_en_th ? {1'b0, in_b_atom[10:4]} :
                           {(hh_use_hi4 ? in_b_atom[7:4] : 4'd0), (hh_use_lo4 ? in_b_atom[3:0] : 4'd0)};

  // HL: TF32/FP16 cross-term, INT8 odd low nibble, or E1 (BF16/Q isolate HL to 0)
  assign hl_a = in_en_th   ? {1'b0, in_a_atom[10:4]} :
                in_en_int8 ? in_a_atom[15:8] :
                in_en_e    ? {4'd0, in_a_atom[7:4]} :
                             8'd0;
  assign hl_b = in_en_th   ? in_b_atom[3:0] :
                in_en_int8 ? in_b_atom[11:8] :
                in_en_e    ? in_b_atom[7:4] :
                             4'd0;

  // LH: TF32/FP16 cross-term, INT8 odd high nibble, E2, or Q odd (BF16 isolates LH to 0)
  assign lh_a = in_en_th   ? in_a_atom[3:0] :
                in_en_int8 ? in_b_atom[15:12] :
                in_en_e    ? in_a_atom[11:8] :
                in_en_q    ? in_a_atom[7:4] :
                             4'd0;
  assign lh_b = in_en_th   ? {1'b0, in_b_atom[10:4]} :
                in_en_int8 ? in_a_atom[15:8] :
                in_en_e    ? {4'd0, in_b_atom[11:8]} :
                in_en_q    ? {4'd0, in_b_atom[7:4]} :
                             8'd0;

  // LL: TF32/FP16 and Q even share [3:0], E3 uses [15:12] (single 2-to-1 mux; BF16/INT8 isolate to 0)
  assign ll_a = in_en_e ? in_a_atom[15:12] : (ll_active ? in_a_atom[3:0] : 4'd0);
  assign ll_b = in_en_e ? in_b_atom[15:12] : (ll_active ? in_b_atom[3:0] : 4'd0);

  // 2. Physical unsigned multiplier leaves
  wire [         2*`DP_MUL_HI-1:0] hh;
  wire [`DP_MUL_HI+`DP_MUL_LO-1:0] hl;
  wire [`DP_MUL_HI+`DP_MUL_LO-1:0] lh;
  wire [         2*`DP_MUL_LO-1:0] ll;

  dp_mul_unsigned #(.A_W(`DP_MUL_HI), .B_W(`DP_MUL_HI)) u_hh_mul (.in_a(hh_a), .in_b(hh_b), .out_product(hh));
  dp_mul_unsigned #(.A_W(`DP_MUL_HI), .B_W(`DP_MUL_LO)) u_hl_mul (.in_a(hl_a), .in_b(hl_b), .out_product(hl));
  dp_mul_unsigned #(.A_W(`DP_MUL_LO), .B_W(`DP_MUL_HI)) u_lh_mul (.in_a(lh_a), .in_b(lh_b), .out_product(lh));
  dp_mul_unsigned #(.A_W(`DP_MUL_LO), .B_W(`DP_MUL_LO)) u_ll_mul (.in_a(ll_a), .in_b(ll_b), .out_product(ll));

  // 3. Concatenation-based recombination: one shared 12b adder + one 18b TF32/FP16 adder
  // TF32/FP16: hh<<8 and ll do not overlap -> ({hh[13:0], ll[7:4]} + (hl[10:0] + lh[10:0])) concat ll[3:0].
  // INT8 odd:  max 128*128=16384 -> ({4'd0, hl[11:4]} + lh[11:0]) fits in 12b, concat hl[3:0].
  wire [11:0]                 mid_add_a;
  wire [11:0]                 mid_sum;
  wire [17:0]                 th_upper;
  wire [`DP_PRODUCT_W-1:0]    th_prod;
  wire [`DP_INT_PRODUCT_W-2:0] int8_odd_prod;

  assign mid_add_a     = in_en_int8 ? {4'd0, hl[11:4]} : {1'b0, hl[10:0]};
  assign mid_sum       = mid_add_a + lh;
  assign int8_odd_prod = {mid_sum[10:0], hl[3:0]};
  assign th_upper      = {hh[13:0], ll[7:4]} + {6'd0, mid_sum};
  assign th_prod       = {th_upper, ll[3:0]};

  // 4. Compact outputs with minimal slice-level muxing
  assign out_p0 = {
    in_en_th ? th_prod[21:16] : 6'd0,
    in_en_th ? th_prod[15:8]  : hh[15:8],
    in_en_th ? th_prod[7:0]   : (in_en_q ? ll : hh[7:0])
  };
  assign out_p1 = {
    in_en_int8 ? int8_odd_prod[14:8] : 7'd0,
    in_en_int8 ? int8_odd_prod[7:0]  : (in_en_q ? lh[7:0] : hl[7:0])
  };
  assign out_p2 = lh[7:0];
  assign out_p3 = ll[7:0];

endmodule
