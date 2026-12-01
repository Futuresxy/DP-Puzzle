`timescale 1ns/1ps

// Checks every compact product slot of either frozen lane probe against the same file.
module dp_mul_compare_tb;
  reg [3:0] in_datatype;
  reg        in_enable;
  reg [31:0] in_a_payload;
  reg [31:0] in_b_payload;
  wire [21:0] out_p0;
  wire [21:0] out_p1;
  wire [15:0] out_p2;
  wire [15:0] out_p3;
  wire [31:0] out_e_hi;

  reg [4095:0] vector_path;
  reg [107:0]  expected_products;
  integer vector_file;
  integer record_count;
  integer fields_read;
  integer record_index;

  `DUT u_dut (
    .in_datatype  (in_datatype),
    .in_enable    (in_enable),
    .in_a_payload (in_a_payload),
    .in_b_payload (in_b_payload),
    .out_p0       (out_p0),
    .out_p1       (out_p1),
    .out_p2       (out_p2),
    .out_p3       (out_p3),
    .out_e_hi     (out_e_hi)
  );

  initial begin
    if (!$value$plusargs("VECTORS=%s", vector_path)) begin
      $display("FAIL missing +VECTORS");
      $finish;
    end
    vector_file = $fopen(vector_path, "r");
    if (vector_file == 0) begin
      $display("FAIL cannot open vector file");
      $finish;
    end
    fields_read = $fscanf(vector_file, "%d", record_count);
    if (fields_read != 1 || record_count < 1) begin
      $display("FAIL invalid vector count");
      $finish;
    end
    for (record_index = 0; record_index < record_count; record_index = record_index + 1) begin
      fields_read = $fscanf(vector_file, "%h %b %h %h %h",
                           in_datatype, in_enable, in_a_payload, in_b_payload, expected_products);
      #1;
      if (fields_read != 5 || {out_e_hi, out_p3, out_p2, out_p1, out_p0} !== expected_products) begin
        $display("FAIL row=%0d type=%h enable=%b A=%h B=%h want=%h got=%h",
                 record_index, in_datatype, in_enable, in_a_payload, in_b_payload, expected_products,
                 {out_e_hi, out_p3, out_p2, out_p1, out_p0});
        $finish;
      end
    end
    $fclose(vector_file);
    $display("PASS %0d vectors", record_count);
    $finish;
  end
endmodule
