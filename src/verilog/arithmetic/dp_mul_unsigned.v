`include "dp_defs.vh"

// Combinational unsigned multiplier primitive; operand isolation is owned by the caller.
// Precision / signal | S | I     | F
// ------------------ | - | ----- | -----
// Input A            | 0 | ia    | fa
// Input B            | 0 | ib    | fb
// Product            | 0 | ia+ib | fa+fb
module dp_mul_unsigned #(
  parameter integer A_W = 8,
  parameter integer B_W = 8,
  parameter integer FAST = 0
) (
  input  wire [      A_W-1:0] in_a,
  input  wire [      B_W-1:0] in_b,
  output wire [A_W+B_W-1:0]   out_product
);

  function integer reduced_rows;
    input integer initial_rows;
    input integer levels;
    integer level_index;
    begin
      reduced_rows = initial_rows;
      for (level_index = 0; level_index < levels; level_index = level_index + 1) begin
        reduced_rows = 2 * (reduced_rows / 3) + (reduced_rows % 3);
      end
    end
  endfunction

  generate
    if ((FAST != 0) && (B_W >= 2)) begin : g_carry_save
      localparam integer PRODUCT_W = A_W + B_W;
      localparam integer LEVELS = $clog2(B_W) + 2;

      wire [PRODUCT_W-1:0] partial_products [0:B_W-1];

      genvar row_index;
      for (row_index = 0; row_index < B_W; row_index = row_index + 1) begin : g_partial
        assign partial_products[row_index] =
          {{(B_W-row_index){1'b0}}, (in_a & {A_W{in_b[row_index]}}), {row_index{1'b0}}};
      end

      genvar level_index;
      for (level_index = 0; level_index < LEVELS; level_index = level_index + 1) begin : g_reduce
        localparam integer INPUT_ROWS  = reduced_rows(B_W, level_index);
        localparam integer OUTPUT_ROWS = reduced_rows(B_W, level_index + 1);
        localparam integer COMPRESSORS = INPUT_ROWS / 3;
        wire [PRODUCT_W-1:0] input_rows [0:INPUT_ROWS-1];
        wire [PRODUCT_W-1:0] output_rows [0:OUTPUT_ROWS-1];

        for (row_index = 0; row_index < INPUT_ROWS; row_index = row_index + 1) begin : g_input
          if (level_index == 0) begin : g_first
            assign input_rows[row_index] = partial_products[row_index];
          end else begin : g_next
            assign input_rows[row_index] = g_reduce[level_index-1].output_rows[row_index];
          end
        end

        for (row_index = 0; row_index < COMPRESSORS; row_index = row_index + 1) begin : g_compress
          dp_csa_3to2 #(.W(PRODUCT_W)) u_reduce (
            .in_a      (input_rows[3*row_index]),
            .in_b      (input_rows[3*row_index+1]),
            .in_c      (input_rows[3*row_index+2]),
            .out_sum   (output_rows[2*row_index]),
            .out_carry (output_rows[2*row_index+1])
          );
        end

        for (row_index = 0; row_index < INPUT_ROWS % 3; row_index = row_index + 1) begin : g_tail
          assign output_rows[2*COMPRESSORS+row_index] = input_rows[3*COMPRESSORS+row_index];
        end
      end

      dp_fast_add #(.W(PRODUCT_W)) u_product_cpa (
        .in_a     (g_reduce[LEVELS-1].output_rows[0]),
        .in_b     (g_reduce[LEVELS-1].output_rows[1]),
        .in_carry (1'b0),
        .out_sum  (out_product)
      );
    end else begin : g_inferred
      assign out_product = in_a * in_b;
    end
  endgenerate

endmodule
