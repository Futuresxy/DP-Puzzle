// Stage 7 parameterized carry-save SOP reduction tree supporting N=2..17 leaves plus optional
// delayed +1 carry-in (in_cin_sum) from Stage 6 ones' complement, resolved by a single CPA.
// Covers arbitrary group counts from 1 to 16 groups + C (e.g., E64/Q32E64 up to E256/Q128E256).
// Float format: S1 I(1+clog2(N)) F(W-2); INT format: S1 I(32+clog2(N)) F(W-33).
module dp_final_csa_sum #(
  parameter integer N       = 5,              // Active group count plus one C leaf (2..17)
  parameter integer W       = 37,             // Stage 6 leaf width (two's or ones' complement)
  parameter integer SUM_W   = W + $clog2(N),  // Full output width including reduction growth bits
  parameter integer CIN_W   = $clog2(N + 1),  // Delayed +1 popcount width from Stage 6
  parameter integer USE_CIN = 0               // 1 folds in_cin_sum into CSA tree (0 for legacy TC)
) (
  input  wire [        N*W-1:0] in_values,
  input  wire [      CIN_W-1:0] in_cin_sum,
  input  wire                   in_c_override_en,
  input  wire [      SUM_W-1:0] in_c_override,
  output wire signed [SUM_W-1:0] out_sum
);

  localparam integer OPERANDS = (USE_CIN != 0) ? (N + 1) : N;
  localparam integer PAD_MAX  = (OPERANDS <= 8)  ? 8  :
                                (OPERANDS <= 16) ? 16 : 18;

  // 1. Sign-extend all N leaves and append optional zero-extended delayed +1 carry term
  wire [SUM_W-1:0] operands [0:PAD_MAX-1];

  genvar op_index;
  generate
    for (op_index = 0; op_index < PAD_MAX; op_index = op_index + 1) begin : g_prepare_operands
      if (op_index < N - 1) begin : g_group_leaf
        assign operands[op_index] = {
          {(SUM_W - W){in_values[(op_index+1)*W-1]}},
          in_values[op_index*W+:W]
        };
      end else if (op_index == N - 1) begin : g_c_leaf
        assign operands[op_index] = in_c_override_en ?
                                    in_c_override :
                                    {{(SUM_W - W){in_values[N*W-1]}}, in_values[(N-1)*W+:W]};
      end else if ((USE_CIN != 0) && (op_index == N)) begin : g_cin_leaf
        assign operands[op_index] = {{(SUM_W - CIN_W){1'b0}}, in_cin_sum};
      end else begin : g_zero_pad
        assign operands[op_index] = {SUM_W{1'b0}};
      end
    end
  endgenerate

  // 2. Balanced carry-save compressor tree selected by total operand count M (2..18)
  wire [SUM_W-1:0] total_sum;
  wire [SUM_W-1:0] total_carry;

  generate
    if (OPERANDS == 2) begin : g_csa_2
      assign total_sum   = operands[0];
      assign total_carry = operands[1];
    end else if (OPERANDS == 3) begin : g_csa_3
      dp_csa_3to2 #(
        .W (SUM_W)
      ) u_csa_3 (
        .in_a      (operands[0]),
        .in_b      (operands[1]),
        .in_c      (operands[2]),
        .out_sum   (total_sum),
        .out_carry (total_carry)
      );
    end else if (OPERANDS == 4) begin : g_csa_4
      dp_csa_4to2 #(
        .W (SUM_W)
      ) u_csa_4 (
        .in_a      (operands[0]),
        .in_b      (operands[1]),
        .in_c      (operands[2]),
        .in_d      (operands[3]),
        .out_sum   (total_sum),
        .out_carry (total_carry)
      );
    end else if (OPERANDS == 5) begin : g_csa_5
      wire [SUM_W-1:0] lvl1_sum;
      wire [SUM_W-1:0] lvl1_carry;

      dp_csa_4to2 #(
        .W (SUM_W)
      ) u_csa_l1 (
        .in_a      (operands[0]),
        .in_b      (operands[1]),
        .in_c      (operands[2]),
        .in_d      (operands[3]),
        .out_sum   (lvl1_sum),
        .out_carry (lvl1_carry)
      );

      dp_csa_3to2 #(
        .W (SUM_W)
      ) u_csa_l2 (
        .in_a      (lvl1_sum),
        .in_b      (lvl1_carry),
        .in_c      (operands[4]),
        .out_sum   (total_sum),
        .out_carry (total_carry)
      );
    end else if (OPERANDS == 6) begin : g_csa_6
      // Parallel 3:2 + 3:2 -> 4:2 keeps 5-XOR depth identical to 5-operand tree while absorbing cin
      wire [SUM_W-1:0] left_sum;
      wire [SUM_W-1:0] left_carry;
      wire [SUM_W-1:0] right_sum;
      wire [SUM_W-1:0] right_carry;

      dp_csa_3to2 #(
        .W (SUM_W)
      ) u_csa_l1_left (
        .in_a      (operands[0]),
        .in_b      (operands[1]),
        .in_c      (operands[2]),
        .out_sum   (left_sum),
        .out_carry (left_carry)
      );

      dp_csa_3to2 #(
        .W (SUM_W)
      ) u_csa_l1_right (
        .in_a      (operands[3]),
        .in_b      (operands[4]),
        .in_c      (operands[5]),
        .out_sum   (right_sum),
        .out_carry (right_carry)
      );

      dp_csa_4to2 #(
        .W (SUM_W)
      ) u_csa_l2 (
        .in_a      (left_sum),
        .in_b      (left_carry),
        .in_c      (right_sum),
        .in_d      (right_carry),
        .out_sum   (total_sum),
        .out_carry (total_carry)
      );
    end else if (OPERANDS <= 8) begin : g_csa_7_8
      wire [SUM_W-1:0] left_sum;
      wire [SUM_W-1:0] left_carry;
      wire [SUM_W-1:0] right_sum;
      wire [SUM_W-1:0] right_carry;

      dp_csa_4to2 #(
        .W (SUM_W)
      ) u_csa_l1_left (
        .in_a      (operands[0]),
        .in_b      (operands[1]),
        .in_c      (operands[2]),
        .in_d      (operands[3]),
        .out_sum   (left_sum),
        .out_carry (left_carry)
      );

      dp_csa_4to2 #(
        .W (SUM_W)
      ) u_csa_l1_right (
        .in_a      (operands[4]),
        .in_b      (operands[5]),
        .in_c      (operands[6]),
        .in_d      (operands[7]),
        .out_sum   (right_sum),
        .out_carry (right_carry)
      );

      dp_csa_4to2 #(
        .W (SUM_W)
      ) u_csa_l2 (
        .in_a      (left_sum),
        .in_b      (left_carry),
        .in_c      (right_sum),
        .in_d      (right_carry),
        .out_sum   (total_sum),
        .out_carry (total_carry)
      );
    end else if (OPERANDS <= 16) begin : g_csa_9_16
      wire [SUM_W-1:0] l1_sum   [0:3];
      wire [SUM_W-1:0] l1_carry [0:3];
      wire [SUM_W-1:0] l2_sum   [0:1];
      wire [SUM_W-1:0] l2_carry [0:1];

      genvar blk_index;
      for (blk_index = 0; blk_index < 4; blk_index = blk_index + 1) begin : g_l1
        dp_csa_4to2 #(
          .W (SUM_W)
        ) u_csa_l1 (
          .in_a      (operands[blk_index*4+0]),
          .in_b      (operands[blk_index*4+1]),
          .in_c      (operands[blk_index*4+2]),
          .in_d      (operands[blk_index*4+3]),
          .out_sum   (l1_sum[blk_index]),
          .out_carry (l1_carry[blk_index])
        );
      end

      for (blk_index = 0; blk_index < 2; blk_index = blk_index + 1) begin : g_l2
        dp_csa_4to2 #(
          .W (SUM_W)
        ) u_csa_l2 (
          .in_a      (l1_sum[blk_index*2+0]),
          .in_b      (l1_carry[blk_index*2+0]),
          .in_c      (l1_sum[blk_index*2+1]),
          .in_d      (l1_carry[blk_index*2+1]),
          .out_sum   (l2_sum[blk_index]),
          .out_carry (l2_carry[blk_index])
        );
      end

      dp_csa_4to2 #(
        .W (SUM_W)
      ) u_csa_l3 (
        .in_a      (l2_sum[0]),
        .in_b      (l2_carry[0]),
        .in_c      (l2_sum[1]),
        .in_d      (l2_carry[1]),
        .out_sum   (total_sum),
        .out_carry (total_carry)
      );
    end else begin : g_csa_17_18
      // Symmetric 10-XOR depth tree for 17..18 operands (16 groups + C + cin):
      // L1: 6x 3:2 (18->12, 2 XOR) -> L2: 3x 4:2 (12->6, +3 XOR) -> L3: 2x 3:2 (6->4, +2 XOR) -> L4: 4:2 (4->2, +3 XOR)
      wire [SUM_W-1:0] l1_sum   [0:5];
      wire [SUM_W-1:0] l1_carry [0:5];
      wire [SUM_W-1:0] l2_sum   [0:2];
      wire [SUM_W-1:0] l2_carry [0:2];
      wire [SUM_W-1:0] l3_sum   [0:1];
      wire [SUM_W-1:0] l3_carry [0:1];

      genvar blk_index;
      for (blk_index = 0; blk_index < 6; blk_index = blk_index + 1) begin : g_l1_18
        dp_csa_3to2 #(
          .W (SUM_W)
        ) u_csa_l1 (
          .in_a      (operands[blk_index*3+0]),
          .in_b      (operands[blk_index*3+1]),
          .in_c      (operands[blk_index*3+2]),
          .out_sum   (l1_sum[blk_index]),
          .out_carry (l1_carry[blk_index])
        );
      end

      for (blk_index = 0; blk_index < 3; blk_index = blk_index + 1) begin : g_l2_18
        dp_csa_4to2 #(
          .W (SUM_W)
        ) u_csa_l2 (
          .in_a      (l1_sum[blk_index*2+0]),
          .in_b      (l1_carry[blk_index*2+0]),
          .in_c      (l1_sum[blk_index*2+1]),
          .in_d      (l1_carry[blk_index*2+1]),
          .out_sum   (l2_sum[blk_index]),
          .out_carry (l2_carry[blk_index])
        );
      end

      dp_csa_3to2 #(
        .W (SUM_W)
      ) u_csa_l3_left (
        .in_a      (l2_sum[0]),
        .in_b      (l2_carry[0]),
        .in_c      (l2_sum[1]),
        .out_sum   (l3_sum[0]),
        .out_carry (l3_carry[0])
      );

      dp_csa_3to2 #(
        .W (SUM_W)
      ) u_csa_l3_right (
        .in_a      (l2_carry[1]),
        .in_b      (l2_sum[2]),
        .in_c      (l2_carry[2]),
        .out_sum   (l3_sum[1]),
        .out_carry (l3_carry[1])
      );

      dp_csa_4to2 #(
        .W (SUM_W)
      ) u_csa_l4 (
        .in_a      (l3_sum[0]),
        .in_b      (l3_carry[0]),
        .in_c      (l3_sum[1]),
        .in_d      (l3_carry[1]),
        .out_sum   (total_sum),
        .out_carry (total_carry)
      );
    end
  endgenerate

  // 3. Single final carry-propagating adder (CPA)
  dp_fast_add #(.W(SUM_W)) u_final_cpa (
    .in_a     (total_sum),
    .in_b     (total_carry),
    .in_carry (1'b0),
    .out_sum  (out_sum)
  );

  // synthesis translate_off
  initial begin
    if ((OPERANDS < 2) || (OPERANDS > 18)) begin
      $display("ERROR: dp_final_csa_sum supports total operands 2..18");
      $finish;
    end
    if ((W < 2) || (SUM_W < W + $clog2(N))) begin
      $display("ERROR: insufficient carry-save width");
      $finish;
    end
  end
  // synthesis translate_on

endmodule
