// Stage 7 parameterized 3:2 Wallace carry-save compressor tree supporting N=2..17 leaves plus
// optional delayed +1 carry-in (in_cin_sum) from Stage 6 ones' complement, resolved by a single CPA.
// Instantiates exactly (OPERANDS - 2) dp_csa_3to2 compressors with zero dummy zero-padding across
// all group counts from 1 to 16 groups + C (OPERANDS = 2..18).
// Float format: S1 I(1+clog2(N)) F(W-2); INT format: S1 I(32+clog2(N)) F(W-33).
module dp_final_csa_sum #(
  parameter integer N       = 5,              // Active group count plus one C leaf (2..17)
  parameter integer W       = 37,             // Stage 6 leaf width (two's or ones' complement)
  parameter integer SUM_W   = W + $clog2(N),  // Full output width including reduction growth bits
  parameter integer CIN_W   = $clog2(N + 1),  // Delayed +1 popcount width from Stage 6
  parameter integer USE_CIN = 0               // 1 folds in_cin_sum into Wallace tree (0 for legacy TC)
) (
  input  wire [        N*W-1:0] in_values,
  input  wire [      CIN_W-1:0] in_cin_sum,
  input  wire                   in_c_override_en,
  input  wire [      SUM_W-1:0] in_c_override,
  output wire signed [SUM_W-1:0] out_sum
);

  function integer wallace_rows;
    input integer init_rows;
    input integer level_idx;
    integer step;
    begin
      wallace_rows = init_rows;
      for (step = 0; step < level_idx; step = step + 1) begin
        wallace_rows = 2 * (wallace_rows / 3) + (wallace_rows % 3);
      end
    end
  endfunction

  localparam integer OPERANDS = (USE_CIN != 0) ? (N + 1) : N;
  localparam integer LEVELS   = (OPERANDS <= 2)  ? 0 :
                                (OPERANDS <= 3)  ? 1 :
                                (OPERANDS <= 4)  ? 2 :
                                (OPERANDS <= 6)  ? 3 :
                                (OPERANDS <= 9)  ? 4 :
                                (OPERANDS <= 13) ? 5 : 6;

  // 1. Sign-extend all N leaves and append optional zero-extended delayed +1 carry term
  wire [SUM_W-1:0] operands [0:OPERANDS-1];

  genvar op_index;
  generate
    for (op_index = 0; op_index < OPERANDS; op_index = op_index + 1) begin : g_prepare_operands
      if (op_index < N - 1) begin : g_group_leaf
        assign operands[op_index] = {
          {(SUM_W - W){in_values[(op_index+1)*W-1]}},
          in_values[op_index*W+:W]
        };
      end else if (op_index == N - 1) begin : g_c_leaf
        assign operands[op_index] = in_c_override_en ?
                                    in_c_override :
                                    {{(SUM_W - W){in_values[N*W-1]}}, in_values[(N-1)*W+:W]};
      end else begin : g_cin_leaf
        assign operands[op_index] = {{(SUM_W - CIN_W){1'b0}}, in_cin_sum};
      end
    end
  endgenerate

  // 2. Exact 3:2 Wallace compressor tree reducing OPERANDS (2..18) rows to 2 rows with 0 zero-padding
  wire [SUM_W-1:0] total_sum;
  wire [SUM_W-1:0] total_carry;

  generate
    if (LEVELS == 0) begin : g_wallace_direct
      assign total_sum   = operands[0];
      assign total_carry = operands[1];
    end else begin : g_wallace_tree
      genvar lvl_index;
      genvar row_index;
      for (lvl_index = 0; lvl_index < LEVELS; lvl_index = lvl_index + 1) begin : g_level
        localparam integer IN_ROWS  = wallace_rows(OPERANDS, lvl_index);
        localparam integer OUT_ROWS = wallace_rows(OPERANDS, lvl_index + 1);
        localparam integer N_CSA    = IN_ROWS / 3;
        localparam integer N_PASS   = IN_ROWS % 3;

        wire [SUM_W-1:0] level_in  [0:IN_ROWS-1];
        wire [SUM_W-1:0] level_out [0:OUT_ROWS-1];

        for (row_index = 0; row_index < IN_ROWS; row_index = row_index + 1) begin : g_bind_in
          if (lvl_index == 0) begin : g_from_ops
            assign level_in[row_index] = operands[row_index];
          end else begin : g_from_prev
            assign level_in[row_index] = g_level[lvl_index-1].level_out[row_index];
          end
        end

        for (row_index = 0; row_index < N_CSA; row_index = row_index + 1) begin : g_csa32
          dp_csa_3to2 #(
            .W (SUM_W)
          ) u_csa32 (
            .in_a      (level_in[3*row_index+0]),
            .in_b      (level_in[3*row_index+1]),
            .in_c      (level_in[3*row_index+2]),
            .out_sum   (level_out[2*row_index+0]),
            .out_carry (level_out[2*row_index+1])
          );
        end

        for (row_index = 0; row_index < N_PASS; row_index = row_index + 1) begin : g_pass
          assign level_out[2*N_CSA+row_index] = level_in[3*N_CSA+row_index];
        end
      end

      assign total_sum   = g_level[LEVELS-1].level_out[0];
      assign total_carry = g_level[LEVELS-1].level_out[1];
    end
  endgenerate

  // 3. Single final carry-propagating adder (CPA)
  assign out_sum = $signed(total_sum) + $signed(total_carry);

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
    if (wallace_rows(OPERANDS, LEVELS) != 2) begin
      $display("ERROR: Wallace tree did not reduce OPERANDS=%0d to 2 rows", OPERANDS);
      $finish;
    end
  end
  // synthesis translate_on

endmodule
