// Parallel signed comparison for a small set of exponent candidates. Lower index wins ties.
// The one-hot output is all zero when no source participates.
module dp_max_select #(
  parameter integer N = 5,
  parameter integer W = 10
) (
  input  wire [N*W-1:0] in_values,
  input  wire [  N-1:0] in_active,
  output wire [  N-1:0] out_select
);
  wire [N-1:0] loses_to [0:N-1];

  genvar candidate_index;
  genvar peer_index;
  for (candidate_index = 0; candidate_index < N; candidate_index = candidate_index + 1) begin : g_candidate
    for (peer_index = 0; peer_index < N; peer_index = peer_index + 1) begin : g_peer
      if (peer_index > candidate_index) begin : g_compare
        wire peer_greater;

        assign peer_greater = $signed(in_values[peer_index*W+:W]) >
                              $signed(in_values[candidate_index*W+:W]);
        assign loses_to[candidate_index][peer_index] = in_active[peer_index] & peer_greater;
        assign loses_to[peer_index][candidate_index] = in_active[candidate_index] & ~peer_greater;
      end else if (peer_index == candidate_index) begin : g_self
        assign loses_to[candidate_index][peer_index] = 1'b0;
      end
    end
    assign out_select[candidate_index] = in_active[candidate_index] & ~(|loses_to[candidate_index]);
  end
endmodule
