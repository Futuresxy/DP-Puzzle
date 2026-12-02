`include "dp_defs.vh"

// S2 mantissa products. Full-width and nibble paths run in parallel so TH
// products require a single carry-propagate addition and INT8 odd has no recombine.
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

  localparam integer NIBBLE_PRODUCT_W = 2 * `DP_MUL_LO;
  localparam integer ODD_PRODUCT_W    = 2 * `DP_QUARTER_W;

  wire                          full_active;
  wire [`DP_MANT_W-1:0]         full_a;
  wire [`DP_MANT_W-1:0]         full_b;
  wire [`DP_PRODUCT_W-1:0]      full_product;
  wire [ODD_PRODUCT_W-1:0]       int8_odd_product;
  wire [NIBBLE_PRODUCT_W-1:0]    nibble_product [0:3];

  assign full_active = in_en_th | in_en_bf16 | in_en_int8;
  assign full_a = {({(`DP_MANT_W-`DP_MUL_HI){in_en_th}} & in_a_atom[`DP_MANT_W-1:`DP_MUL_HI]),
                   ({`DP_MUL_HI{full_active}} & in_a_atom[`DP_MUL_HI-1:0])};
  assign full_b = {({(`DP_MANT_W-`DP_MUL_HI){in_en_th}} & in_b_atom[`DP_MANT_W-1:`DP_MUL_HI]),
                   ({`DP_MUL_HI{full_active}} & in_b_atom[`DP_MUL_HI-1:0])};

  dp_mul_unsigned #(.A_W(`DP_MANT_W), .B_W(`DP_MANT_W), .FAST(1)) u_full_product (
    .in_a        (full_a),
    .in_b        (full_b),
    .out_product (full_product)
  );

  dp_mul_unsigned #(.A_W(`DP_QUARTER_W), .B_W(`DP_QUARTER_W), .FAST(1)) u_int8_odd_product (
    .in_a        ({`DP_QUARTER_W{in_en_int8}} & in_a_atom[`DP_QUARTER_W+:`DP_QUARTER_W]),
    .in_b        ({`DP_QUARTER_W{in_en_int8}} & in_b_atom[`DP_QUARTER_W+:`DP_QUARTER_W]),
    .out_product (int8_odd_product)
  );

  genvar element_index;
  for (element_index = 0; element_index < 4; element_index = element_index + 1) begin : g_nibble
    wire nibble_active;

    assign nibble_active = in_en_e | ((element_index < 2) & in_en_q);
    dp_mul_unsigned #(.A_W(`DP_MUL_LO), .B_W(`DP_MUL_LO)) u_nibble_product (
      .in_a        ({`DP_MUL_LO{nibble_active}} & in_a_atom[element_index*`DP_MUL_LO+:`DP_MUL_LO]),
      .in_b        ({`DP_MUL_LO{nibble_active}} & in_b_atom[element_index*`DP_MUL_LO+:`DP_MUL_LO]),
      .out_product (nibble_product[element_index])
    );
  end

  assign out_p0 = full_product | {{(`DP_PRODUCT_W-NIBBLE_PRODUCT_W){1'b0}}, nibble_product[0]};
  assign out_p1 = int8_odd_product[`DP_INT_PRODUCT_W-2:0] |
                  {{(`DP_INT_PRODUCT_W-1-NIBBLE_PRODUCT_W){1'b0}}, nibble_product[1]};
  assign out_p2 = nibble_product[2];
  assign out_p3 = nibble_product[3];
endmodule
