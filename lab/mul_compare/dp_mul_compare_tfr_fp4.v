`include "dp_defs.vh"

// One unscaled E2M1 branch, adapted to the common unsigned I6F2 product boundary.
// Keep the TFR significand multiply and exponent separate until the output adapter.
module dp_mul_compare_tfr_fp4 (
  input  wire [`DP_UNPACK_MANT_W-1:0] in_a_payload,
  input  wire [`DP_UNPACK_MANT_W-1:0] in_b_payload,
  output wire [2*`DP_UNPACK_MANT_W-1:0] out_products
);

  genvar pair_index;
  genvar element_index;
  generate
    for (pair_index = 0; pair_index < `DP_E_LANES / 2; pair_index = pair_index + 1) begin : g_pair
      wire [3:0] a_significands;
      wire [3:0] b_significands;
      wire [7:0] product_significands;

      VX_tcu_tfr_wmul #(
        .N       (2),
        .LANES   (2),
        .USE_DSP (0),
        .OUT_REG (0)
      ) u_mul (
        .clk    (1'b0),
        .enable (1'b1),
        .a      (a_significands),
        .b      (b_significands),
        .p      (product_significands)
      );

      for (element_index = 0; element_index < 2; element_index = element_index + 1) begin : g_element
        localparam integer SLOT = 2 * pair_index + element_index;
        localparam integer INPUT_OFFSET = `DP_MUL_LO * SLOT;
        localparam integer PRODUCT_OFFSET = 2 * `DP_MUL_LO * SLOT;
        wire [2:0] a_element;
        wire [2:0] b_element;
        wire [1:0] a_exponent;
        wire [1:0] b_exponent;
        wire [2:0] product_exponent;
        wire [3:0] product_significand;
        wire [7:0] product_magnitude;

        assign a_element = in_a_payload[INPUT_OFFSET+:3];
        assign b_element = in_b_payload[INPUT_OFFSET+:3];
        assign a_significands[2*element_index+:2] = (|a_element[2:1]) ? {1'b1, a_element[0]} : 2'b01;
        assign b_significands[2*element_index+:2] = (|b_element[2:1]) ? {1'b1, b_element[0]} : 2'b01;
        assign a_exponent = {a_element[2] & a_element[1], a_element[2] & ~a_element[1]};
        assign b_exponent = {b_element[2] & b_element[1], b_element[2] & ~b_element[1]};
        assign product_exponent = {1'b0, a_exponent} + {1'b0, b_exponent};
        assign product_significand = product_significands[4*element_index+:4];
        assign product_magnitude = {4'd0, product_significand} << product_exponent;
        assign out_products[PRODUCT_OFFSET+:8] = ((|a_element) & (|b_element)) ? product_magnitude : 8'd0;
      end
    end
  endgenerate

endmodule
