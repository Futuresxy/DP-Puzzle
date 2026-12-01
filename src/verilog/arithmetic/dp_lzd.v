`include "dp_defs.vh"

// Combinational leading-zero detector (LZD) using 4-bit LUTs and an adder-free power-of-2 tree.
// Zero-pads in_magnitude on the LSBs to P2_W = 2^K (W <= 64), eliminating all adders,
// recursion, and Verilator UNOPTFLAT dependencies. Returns out_count = 0, out_active = 0 on zero.
module dp_lzd #(
  parameter integer W       = 30,
  parameter integer COUNT_W = $clog2(W + 1)
) (
  input  wire [      W-1:0] in_magnitude,
  output wire [COUNT_W-1:0] out_count,
  output wire               out_active
);

  localparam integer K       = (W <= 4) ? 2 : $clog2(W);
  localparam integer P2_W    = (1 << K);
  localparam integer NIBBLES = P2_W / 4;
  localparam integer LEVELS  = K - 2; // 0..4 merge levels above 4-bit LUTs (covers W = 2..64)

  generate
    if (W == 1) begin : g_single_bit
      assign out_active = in_magnitude[0];
      assign out_count  = {COUNT_W{1'b0}};
    end else begin : g_tree
      // Left-align input into power-of-2 container so LSB zero padding never alters leading-zero index
      wire [P2_W-1:0] aligned_in;

      if (P2_W == W) begin : g_exact_p2
        assign aligned_in = in_magnitude;
      end else begin : g_lsb_zero_pad
        assign aligned_in = {in_magnitude, {(P2_W - W){1'b0}}};
      end

      // Stage outputs for 4-bit LUT level (l0) and up to 4 adder-free merge levels (l1..l4)
      wire [NIBBLES-1:0] l0_act;
      wire [1:0]         l0_cnt [0:NIBBLES-1];
      wire               root_act;
      wire [K-1:0]       root_cnt;

      genvar idx;
      // Level 0: parallel 4-bit LUTs (3 gates per bit pair; padded LSB nibbles optimize away)
      for (idx = 0; idx < NIBBLES; idx = idx + 1) begin : g_nibble
        wire [3:0] nib;
        assign nib            = aligned_in[idx*4+:4];
        assign l0_act[idx]    = |nib;
        assign l0_cnt[idx][1] = ~nib[3] & ~nib[2] & (nib[1] | nib[0]);
        assign l0_cnt[idx][0] = ~nib[3] & (nib[2] | (~nib[1] & nib[0]));
      end

      if (LEVELS == 0) begin : g_lvl0_out
        assign root_act = l0_act[0];
        assign root_cnt = l0_cnt[0];
      end else begin : g_lvl1
        localparam integer N1 = NIBBLES / 2;
        wire [N1-1:0] l1_act;
        wire [2:0]    l1_cnt [0:N1-1];

        for (idx = 0; idx < N1; idx = idx + 1) begin : g_m1
          wire hi_a;
          wire lo_a;
          assign hi_a        = l0_act[2*idx+1];
          assign lo_a        = l0_act[2*idx];
          assign l1_act[idx] = hi_a | lo_a;
          assign l1_cnt[idx] = (~hi_a & lo_a) ? {1'b1, l0_cnt[2*idx]} : {1'b0, l0_cnt[2*idx+1]};
        end

        if (LEVELS == 1) begin : g_lvl1_out
          assign root_act = l1_act[0];
          assign root_cnt = l1_cnt[0];
        end else begin : g_lvl2
          localparam integer N2 = N1 / 2;
          wire [N2-1:0] l2_act;
          wire [3:0]    l2_cnt [0:N2-1];

          for (idx = 0; idx < N2; idx = idx + 1) begin : g_m2
            wire hi_a;
            wire lo_a;
            assign hi_a        = l1_act[2*idx+1];
            assign lo_a        = l1_act[2*idx];
            assign l2_act[idx] = hi_a | lo_a;
            assign l2_cnt[idx] = (~hi_a & lo_a) ? {1'b1, l1_cnt[2*idx]} : {1'b0, l1_cnt[2*idx+1]};
          end

          if (LEVELS == 2) begin : g_lvl2_out
            assign root_act = l2_act[0];
            assign root_cnt = l2_cnt[0];
          end else begin : g_lvl3
            localparam integer N3 = N2 / 2;
            wire [N3-1:0] l3_act;
            wire [4:0]    l3_cnt [0:N3-1];

            for (idx = 0; idx < N3; idx = idx + 1) begin : g_m3
              wire hi_a;
              wire lo_a;
              assign hi_a        = l2_act[2*idx+1];
              assign lo_a        = l2_act[2*idx];
              assign l3_act[idx] = hi_a | lo_a;
              assign l3_cnt[idx] = (~hi_a & lo_a) ? {1'b1, l2_cnt[2*idx]} : {1'b0, l2_cnt[2*idx+1]};
            end

            if (LEVELS == 3) begin : g_lvl3_out
              assign root_act = l3_act[0];
              assign root_cnt = l3_cnt[0];
            end else begin : g_lvl4
              wire hi_a;
              wire lo_a;
              assign hi_a     = l3_act[1];
              assign lo_a     = l3_act[0];
              assign root_act = hi_a | lo_a;
              assign root_cnt = (~hi_a & lo_a) ? {1'b1, l3_cnt[0]} : {1'b0, l3_cnt[1]};
            end
          end
        end
      end

      assign out_active = root_act;
      if (COUNT_W == K) begin : g_out_exact
        assign out_count = root_cnt;
      end else if (COUNT_W > K) begin : g_out_ext
        assign out_count = {{(COUNT_W - K){1'b0}}, root_cnt};
      end else begin : g_out_trim
        assign out_count = root_cnt[COUNT_W-1:0];
      end
    end
  endgenerate

endmodule
