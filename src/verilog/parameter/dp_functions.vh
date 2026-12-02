// Pure Verilog constant and arithmetic helper functions included inside module scope.

// Merge two 2-bit special-value codes via bitwise OR:
// 2'b00 = finite, 2'b01 = +Inf, 2'b10 = -Inf, 2'b11 = NaN ((+Inf)|(-Inf) = NaN).
function automatic [`DP_SPECIAL_W-1:0] merge_special(
  input [`DP_SPECIAL_W-1:0] operand_a,
  input [`DP_SPECIAL_W-1:0] operand_b
);
  begin
    merge_special = operand_a | operand_b;
  end
endfunction

// Active element count per 32-bit lane for the given datatype encoding.
function automatic integer elements(
  input [`DP_TYPE_W-1:0] datatype
);
  begin
    case (datatype)
      `DP_DT_TF32:                               elements = 1;
      `DP_DT_FP16, `DP_DT_BF16:                  elements = 2;
      `DP_DT_MXFP4, `DP_DT_NVFP4, `DP_DT_HIF4:  elements = `DP_E_LANES;
      default:                                   elements = `DP_Q_LANES;
    endcase
  end
endfunction

// Associated block scale format for the given element datatype.
function automatic [`DP_SCALE_TYPE_W-1:0] scale_type(
  input [`DP_TYPE_W-1:0] datatype
);
  begin
    case (datatype)
      `DP_DT_MX8_E4M3,
      `DP_DT_MX8_E5M2,
      `DP_DT_MX6_E3M2,
      `DP_DT_MX6_E2M3,
      `DP_DT_MXFP4:  scale_type = `DP_SC_E8M0;
      `DP_DT_NVFP4:  scale_type = `DP_SC_E4M3;
      `DP_DT_HIF4:   scale_type = `DP_SC_E6M2;
      default:       scale_type = `DP_SC_NONE;
    endcase
  end
endfunction

// Unpacked element exponent bias for each format family.
function automatic integer element_bias(
  input [`DP_TYPE_W-1:0] datatype
);
  begin
    case (datatype)
      `DP_DT_TF32, `DP_DT_BF16: element_bias = `DP_FP32_BIAS;
      `DP_DT_FP16,
      `DP_DT_MX8_E4M3,
      `DP_DT_MX8_E5M2,
      `DP_DT_MX6_E3M2,
      `DP_DT_MX6_E2M3:          element_bias = `DP_Q_BIAS;
      default:                  element_bias = 0;
    endcase
  end
endfunction

// Fractional bit count of an unshifted mantissa product.
function automatic integer product_fraction(
  input [`DP_TYPE_W-1:0] datatype
);
  begin
    case (datatype)
      `DP_DT_TF32, `DP_DT_FP16:    product_fraction = 2 * `DP_FP16_F;
      `DP_DT_BF16:                 product_fraction = 2 * `DP_BF16_F;
      `DP_DT_HIF4:                 product_fraction = 2 * `DP_HIF_ELEMENT_F;
      `DP_DT_MXFP4, `DP_DT_NVFP4:  product_fraction = 2 * `DP_E_ELEMENT_F;
      `DP_DT_INT8:                 product_fraction = 0;
      default:                     product_fraction = 2 * `DP_SCALE_F;
    endcase
  end
endfunction

// Fractional bit position after S3 lane alignment and tree reduction.
// Datatype is a runtime input, so log2(elements(datatype)) uses constant case arms for DC synthesis.
function automatic integer lane_fraction(
  input [`DP_TYPE_W-1:0] datatype,
  input integer          local_width
);
  integer lane_width;
  begin
    lane_width = local_width + 1 + $clog2(`DP_Q_LANES);
    if (datatype == `DP_DT_INT8) begin
      lane_fraction = lane_width - `DP_INT_PRODUCT_W - $clog2(`DP_Q_LANES);
    end else if (elements(datatype) == `DP_E_LANES) begin
      lane_fraction = product_fraction(datatype) + `DP_E_GUARD + lane_width -
                      (`DP_E_PAIR_W + `DP_E_GUARD + $clog2(`DP_E_LANES / 2));
    end else begin
      case (datatype)
        `DP_DT_TF32:              lane_fraction = local_width - 2 + $clog2(`DP_Q_LANES);
        `DP_DT_FP16, `DP_DT_BF16: lane_fraction = local_width - 2 + $clog2(`DP_Q_LANES) - 1;
        default:                  lane_fraction = local_width - 2;
      endcase
    end
  end
endfunction

// Fractional bit position at group output after S5 scale multiplication.
function automatic integer group_fraction(
  input [`DP_TYPE_W-1:0] datatype,
  input integer          local_width
);
  integer fractional_bits;
  begin
    fractional_bits = lane_fraction(datatype, local_width);
    if (datatype == `DP_DT_NVFP4 | datatype == `DP_DT_HIF4) begin
      group_fraction = fractional_bits + 2 * `DP_SCALE_F - 2 * `DP_SCALE_M;
    end else begin
      group_fraction = fractional_bits;
    end
  end
endfunction

// Signed anchor bit-width covering raw anchor range, post-LZD minimum, and normalization growth.
function automatic integer anchor_width(
  input integer magnitude_width
);
  begin
    anchor_width = 1 +
      $clog2(((-`DP_MIN_RAW_ANCHOR + magnitude_width - 1) > `DP_MAX_RAW_ANCHOR ?
              (-`DP_MIN_RAW_ANCHOR + magnitude_width - 1) : `DP_MAX_RAW_ANCHOR) + 1);
  end
endfunction
