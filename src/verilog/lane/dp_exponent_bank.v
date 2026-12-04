`include "dp_defs.vh"

// Stage 2 combinational lane exponent adder bank (T/H/Q only; 30b compact output).
// HiF4 e2 addition bypasses this bank via a 2-gate half-adder in dp_lane, leaving all 4 adders
// isolated to zero during E and INT8 cycles and trimming wide-adder inputs to a 2-to-1 mux.
module dp_exponent_bank (
  input  wire [`DP_TYPE_W-1:0]         in_datatype,
  input  wire                          in_enable,
  input  wire [`DP_UNPACK_EXP_W-1:0]   in_a_exponents,
  input  wire [`DP_UNPACK_EXP_W-1:0]   in_b_exponents,

  // Compact zero-waste logical exponent sums (2x9b + 2x6b = 30b)
  output wire [`DP_PRODUCT_EXP_W-1:0]  out_e0,
  output wire [`DP_PRODUCT_EXP_W-1:0]  out_e1,
  output wire [`DP_Q_EXP_W:0]          out_e2,
  output wire [`DP_Q_EXP_W:0]          out_e3
);

  // 1. Single-copy T/H/Q format decoding
  wire is_tf32;
  wire is_h;
  wire is_q;

  assign is_tf32 = (in_datatype == `DP_DT_TF32);
  assign is_h    = (in_datatype == `DP_DT_FP16) | (in_datatype == `DP_DT_BF16);
  assign is_q    = (in_datatype == `DP_DT_MX8_E4M3) |
                   (in_datatype == `DP_DT_MX8_E5M2) |
                   (in_datatype == `DP_DT_MX6_E3M2) |
                   (in_datatype == `DP_DT_MX6_E2M3);

  // 2. Two wide (8b -> 9b) and two narrow (5b -> 6b) unsigned exponent adders
  wire [`DP_PRODUCT_EXP_W-1:0] wide_sum   [0:`DP_MUL_BANKS-1];
  wire [        `DP_Q_EXP_W:0] narrow_sum [0:`DP_MUL_BANKS-1];

  genvar bank_index;
  generate
    for (bank_index = 0; bank_index < `DP_MUL_BANKS; bank_index = bank_index + 1) begin : g_bank
      localparam integer EXP_BASE = bank_index * `DP_UNPACK_ATOM_EXP_W;

      wire                   en_h;
      wire                   en_q;
      wire [  `DP_EXP_W-1:0] a_wide;
      wire [  `DP_EXP_W-1:0] b_wide;
      wire [`DP_Q_EXP_W-1:0] a_narrow;
      wire [`DP_Q_EXP_W-1:0] b_narrow;

      assign en_h     = in_enable & (is_h | ((bank_index == 0) & is_tf32));
      assign en_q     = in_enable & is_q;

      assign a_wide   = en_h ? in_a_exponents[EXP_BASE+:`DP_EXP_W] :
                        en_q ? {{(`DP_EXP_W - `DP_Q_EXP_W){1'b0}}, in_a_exponents[EXP_BASE+:`DP_Q_EXP_W]} :
                               {`DP_EXP_W{1'b0}};
      assign b_wide   = en_h ? in_b_exponents[EXP_BASE+:`DP_EXP_W] :
                        en_q ? {{(`DP_EXP_W - `DP_Q_EXP_W){1'b0}}, in_b_exponents[EXP_BASE+:`DP_Q_EXP_W]} :
                               {`DP_EXP_W{1'b0}};
      assign a_narrow = en_q ? in_a_exponents[EXP_BASE+`DP_Q_EXP_W+:`DP_Q_EXP_W] : {`DP_Q_EXP_W{1'b0}};
      assign b_narrow = en_q ? in_b_exponents[EXP_BASE+`DP_Q_EXP_W+:`DP_Q_EXP_W] : {`DP_Q_EXP_W{1'b0}};

      dp_exponent_add #(.W(`DP_EXP_W))   u_wide_add   (.in_a(a_wide),   .in_b(b_wide),   .out_sum(wide_sum[bank_index]));
      dp_exponent_add #(.W(`DP_Q_EXP_W)) u_narrow_add (.in_a(a_narrow), .in_b(b_narrow), .out_sum(narrow_sum[bank_index]));
    end
  endgenerate

  // 3. Compact routing (only e1 needs a 2-to-1 mux between H bank 1 and Q bank 0 odd)
  assign out_e0 = wide_sum[0];
  assign out_e1 = is_q ? {{(`DP_PRODUCT_EXP_W - `DP_Q_EXP_W - 1){1'b0}}, narrow_sum[0]} : wide_sum[1];
  assign out_e2 = wide_sum[1][`DP_Q_EXP_W:0];
  assign out_e3 = narrow_sum[1];

endmodule
