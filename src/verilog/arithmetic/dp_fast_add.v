// Modulo-2**W add with parallel lookahead between short carry groups.
// A late carry input enters each group through the same lookahead as the operand carries.
module dp_fast_add #(
  parameter integer W = 40,
  parameter integer BLOCK_W = 4
) (
  input  wire [W-1:0] in_a,
  input  wire [W-1:0] in_b,
  input  wire         in_carry,
  output wire [W-1:0] out_sum
);
  localparam integer BLOCKS = (W + BLOCK_W - 1) / BLOCK_W;

  wire [BLOCKS-1:0] block_generate;
  wire [BLOCKS-1:0] block_propagate;

  genvar block_index;
  genvar carry_index;
  for (block_index = 0; block_index < BLOCKS; block_index = block_index + 1) begin : g_block
    localparam integer BASE = block_index * BLOCK_W;
    localparam integer SIZE = (W - BASE < BLOCK_W) ? W - BASE : BLOCK_W;

    wire [SIZE-1:0] left_operand;
    wire [SIZE-1:0] right_operand;
    wire [block_index:0] carry_terms;

    assign left_operand                 = in_a[BASE+:SIZE];
    assign right_operand                = in_b[BASE+:SIZE];
    assign block_generate[block_index]  = (left_operand > ~right_operand);
    assign block_propagate[block_index] = &(left_operand | right_operand);

    if (block_index == 0) begin : g_input_carry
      assign carry_terms[0] = in_carry;
    end else begin : g_lookahead
      assign carry_terms[0] = in_carry & (&block_propagate[block_index-1:0]);
      for (carry_index = 1; carry_index <= block_index; carry_index = carry_index + 1) begin : g_term
        if (carry_index == block_index) begin : g_adjacent
          assign carry_terms[carry_index] = block_generate[carry_index-1];
        end else begin : g_propagated
          assign carry_terms[carry_index] = block_generate[carry_index-1] &
                                             (&block_propagate[block_index-1:carry_index]);
        end
      end
    end

    assign out_sum[BASE+:SIZE] = left_operand + right_operand + {{(SIZE-1){1'b0}}, (|carry_terms)};
  end
endmodule
