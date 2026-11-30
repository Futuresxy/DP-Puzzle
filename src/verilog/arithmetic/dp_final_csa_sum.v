// dp_top S7 signed reduction. The parent registers S6/S7, and C is the last leaf.
// All partial rows have SUM_W bits. The only carry-propagating sum is at the output.
module dp_final_csa_sum #(
  // Number of group tokens plus C (one, two, four or eight groups).
  parameter integer N = 5,
  parameter integer W = 40,
  parameter integer SUM_W = W + $clog2(N)
) (
  input wire [N*W-1:0] in_values,
  output wire signed [SUM_W-1:0] out_sum
);
  wire [SUM_W-1:0] values [0:N-1];
  wire [SUM_W-1:0] total_sum;
  wire [SUM_W-1:0] total_carry;
  genvar leaf_index;
  genvar quad_index;

  generate
    for (leaf_index = 0; leaf_index < N; leaf_index = leaf_index + 1) begin : g_extend
      assign values[leaf_index] = {{(SUM_W-W){in_values[(leaf_index+1)*W-1]}}, in_values[leaf_index*W+:W]};
    end
    if (N == 2) begin : g_one_group
      assign total_sum   = values[0];
      assign total_carry = values[1];
    end else if (N == 3) begin : g_two_groups
      dp_csa_3to2 #(.W(SUM_W)) u_group_and_c_compress (
        .in_a(values[0]),
        .in_b(values[1]),
        .in_c(values[2]),
        .out_sum(total_sum),
        .out_carry(total_carry)
      );
    end else begin : g_multi_groups
      // Each four-group partition produces two rows with their final bit weights.
      localparam integer GROUP_QUADS = (N - 1) / 4;
      wire [SUM_W-1:0] quad_sum [0:GROUP_QUADS-1];
      wire [SUM_W-1:0] quad_carry [0:GROUP_QUADS-1];
      wire [SUM_W-1:0] group_sum;
      wire [SUM_W-1:0] group_carry;

      for (quad_index = 0; quad_index < GROUP_QUADS; quad_index = quad_index + 1) begin : g_quad
        localparam integer FIRST_GROUP = 4 * quad_index;
        dp_csa_4to2 #(.W(SUM_W)) u_group_compress (
          .in_a(values[FIRST_GROUP]),
          .in_b(values[FIRST_GROUP+1]),
          .in_c(values[FIRST_GROUP+2]),
          .in_d(values[FIRST_GROUP+3]),
          .out_sum(quad_sum[quad_index]),
          .out_carry(quad_carry[quad_index])
        );
      end
      if (GROUP_QUADS == 2) begin : g_merge
        dp_csa_4to2 #(.W(SUM_W)) u_quad_compress (
          .in_a(quad_sum[0]),
          .in_b(quad_carry[0]),
          .in_c(quad_sum[1]),
          .in_d(quad_carry[1]),
          .out_sum(group_sum),
          .out_carry(group_carry)
        );
      end else begin : g_single_quad
        assign group_sum   = quad_sum[0];
        assign group_carry = quad_carry[0];
      end
      dp_csa_3to2 #(.W(SUM_W)) u_c_compress (
        .in_a(group_sum),
        .in_b(group_carry),
        .in_c(values[N-1]),
        .out_sum(total_sum),
        .out_carry(total_carry)
      );
    end
  endgenerate

  assign out_sum = $signed(total_sum) + $signed(total_carry);

  // synthesis translate_off
  initial begin
    if ((N != 2) && (N != 3) && (N != 5) && (N != 9)) begin
      $display("ERROR: dp_final_csa_sum requires N=2/3/5/9");
      $finish;
    end
    if ((W < 2) || (SUM_W < W+$clog2(N))) begin
      $display("ERROR: insufficient carry-save width");
      $finish;
    end
  end
  // synthesis translate_on
endmodule
