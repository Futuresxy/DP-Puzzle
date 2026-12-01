#ifndef DP_TOP_PACKER_HPP
#define DP_TOP_PACKER_HPP

#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <stdexcept>
#include <string>

namespace dp_eval {

// Matches src/verilog/parameter/dp_defs.vh
enum Datatype : uint8_t {
    DT_TF32       = 0,
    DT_FP16       = 1,
    DT_BF16       = 2,
    DT_MX8_E4M3   = 3,
    DT_MX8_E5M2   = 4,
    DT_MX6_E3M2   = 5,
    DT_MX6_E2M3   = 6,
    DT_MXFP4      = 7,
    DT_NVFP4      = 8,
    DT_HIF4       = 9,
    DT_INT8       = 10,
};

enum ScaleType : uint8_t {
    SC_NONE = 0,
    SC_E8M0 = 1,
    SC_E4M3 = 2,
    SC_E6M2 = 3,
};

enum CType : uint8_t {
    CT_FP32  = 0,
    CT_INT32 = 1,
};

struct FormatSpec {
    std::string name;
    Datatype dt;
    ScaleType scale_type;
    CType c_type;
    uint32_t k_elems;         // Logical K elements per vector for K_FP16=16
    uint32_t payload_bytes;   // Raw bytes per vector in a_data.bin / b_data.bin (always 32 for K_FP16=16)
    uint32_t scale_bytes;     // Raw bytes per vector in a_scale.bin / b_scale.bin (0, 1, 2, or 4)
    bool mask_mxfp6_low2;     // dataset stores u8_high6 [7:2]; enforce low 2 bits = 0 for dp_top
    bool has_hif4_meta;       // dataset has a_e1.bin (u16), a_e2.bin (u8), b_e1.bin, b_e2.bin
};

inline FormatSpec get_format_spec(const std::string& fmt) {
    if (fmt == "tf32")       return {fmt, DT_TF32,     SC_NONE, CT_FP32,  8,  32, 0, false, false};
    if (fmt == "fp16")       return {fmt, DT_FP16,     SC_NONE, CT_FP32,  16, 32, 0, false, false};
    if (fmt == "bf16")       return {fmt, DT_BF16,     SC_NONE, CT_FP32,  16, 32, 0, false, false};
    if (fmt == "mxfp8_e4m3") return {fmt, DT_MX8_E4M3, SC_E8M0, CT_FP32,  32, 32, 1, false, false};
    if (fmt == "mxfp8_e5m2") return {fmt, DT_MX8_E5M2, SC_E8M0, CT_FP32,  32, 32, 1, false, false};
    if (fmt == "mxfp6_e3m2") return {fmt, DT_MX6_E3M2, SC_E8M0, CT_FP32,  32, 32, 1, true,  false};
    if (fmt == "mxfp6_e2m3") return {fmt, DT_MX6_E2M3, SC_E8M0, CT_FP32,  32, 32, 1, true,  false};
    if (fmt == "mxfp4_e2m1") return {fmt, DT_MXFP4,    SC_E8M0, CT_FP32,  64, 32, 2, false, false};
    if (fmt == "nvfp4_e2m1") return {fmt, DT_NVFP4,    SC_E4M3, CT_FP32,  64, 32, 4, false, false};
    if (fmt == "hif4")       return {fmt, DT_HIF4,     SC_E6M2, CT_FP32,  64, 32, 1, false, true};
    if (fmt == "int8")       return {fmt, DT_INT8,     SC_NONE, CT_INT32, 32, 32, 0, false, false};
    throw std::invalid_argument("Unsupported dp_top format: " + fmt);
}

// Packed input word layout directly matching dp_top (K_FP16=16, GROUPS=4) ports.
struct DpTopInput {
    std::array<uint32_t, 8> in_a{};
    std::array<uint32_t, 8> in_b{};
    uint32_t in_c = 0;
    uint32_t in_scale_a = 0;
    uint32_t in_scale_b = 0;
    uint16_t in_hif4_e1_a = 0;
    uint16_t in_hif4_e1_b = 0;
    uint8_t  in_hif4_e2_a = 0;
    uint8_t  in_hif4_e2_b = 0;
    uint8_t  in_a_datatype = 0;
    uint8_t  in_b_datatype = 0;
    uint8_t  in_c_datatype = 0;
    uint8_t  in_scale_a_datatype = 0;
    uint8_t  in_scale_b_datatype = 0;
    uint8_t  in_last = 0;
};

// Broadcast raw block scale bytes to the 4 physical base-group scale slots (32 bits).
//   scale_bytes == 0: NONE -> 0x00000000
//   scale_bytes == 1: [s0, s0, s0, s0] (MXFP8, MXFP6, HiF4)
//   scale_bytes == 2: [s0, s0, s1, s1] (MXFP4: 2 blocks of 32 across 4 groups of 16)
//   scale_bytes == 4: [s0, s1, s2, s3] (NVFP4: 4 blocks of 16 across 4 groups of 16)
inline uint32_t broadcast_scale_4g(const uint8_t* raw_scale, uint32_t scale_bytes) {
    if (scale_bytes == 0) {
        return 0u;
    }
    if (scale_bytes == 1) {
        uint32_t s = static_cast<uint32_t>(raw_scale[0]);
        return s | (s << 8) | (s << 16) | (s << 24);
    }
    if (scale_bytes == 2) {
        uint32_t s0 = static_cast<uint32_t>(raw_scale[0]);
        uint32_t s1 = static_cast<uint32_t>(raw_scale[1]);
        return s0 | (s0 << 8) | (s1 << 16) | (s1 << 24);
    }
    if (scale_bytes == 4) {
        uint32_t s0 = static_cast<uint32_t>(raw_scale[0]);
        uint32_t s1 = static_cast<uint32_t>(raw_scale[1]);
        uint32_t s2 = static_cast<uint32_t>(raw_scale[2]);
        uint32_t s3 = static_cast<uint32_t>(raw_scale[3]);
        return s0 | (s1 << 8) | (s2 << 16) | (s3 << 24);
    }
    throw std::invalid_argument("Unsupported scale_bytes: " + std::to_string(scale_bytes));
}

// Convert 32 raw payload bytes into 8 little-endian uint32_t words for dp_top in_a / in_b.
inline void pack_payload_256b(
    const FormatSpec& spec,
    const uint8_t* raw_bytes,
    std::array<uint32_t, 8>& out_words
) {
    if (spec.mask_mxfp6_low2) {
        // MXFP6 (u8_high6): dataset stores 6-bit element in [7:2]; enforce [1:0] = 0.
        uint8_t masked[32];
        for (size_t i = 0; i < 32; ++i) {
            masked[i] = static_cast<uint8_t>(raw_bytes[i] & 0xFCu);
        }
        std::memcpy(out_words.data(), masked, 32);
    } else if (spec.dt == DT_TF32) {
        // TF32: 8 x uint32_t, enforce low 13 bits = 0 per dp_top interface contract.
        std::memcpy(out_words.data(), raw_bytes, 32);
        for (size_t i = 0; i < 8; ++i) {
            out_words[i] &= 0xFFFFE000u;
        }
    } else {
        // FP16, BF16, MXFP8, MXFP4 (u4x2), NVFP4 (u4x2), HiF4 (u4x2), INT8:
        // Little-endian byte/nibble order directly matches dp_top low-index-in-LSB layout.
        std::memcpy(out_words.data(), raw_bytes, 32);
    }
}

// Assemble a complete dp_top transaction from raw binary dataset slices for case index `idx`.
inline DpTopInput pack_case(
    const FormatSpec& spec,
    const uint8_t* raw_a,
    const uint8_t* raw_b,
    uint32_t raw_c,
    const uint8_t* raw_scale_a,
    const uint8_t* raw_scale_b,
    uint16_t raw_e1_a,
    uint16_t raw_e1_b,
    uint8_t raw_e2_a,
    uint8_t raw_e2_b,
    bool is_last
) {
    DpTopInput pkt;
    pack_payload_256b(spec, raw_a, pkt.in_a);
    pack_payload_256b(spec, raw_b, pkt.in_b);
    pkt.in_c = raw_c;

    pkt.in_a_datatype = static_cast<uint8_t>(spec.dt);
    pkt.in_b_datatype = static_cast<uint8_t>(spec.dt);
    pkt.in_c_datatype = static_cast<uint8_t>(spec.c_type);
    pkt.in_scale_a_datatype = static_cast<uint8_t>(spec.scale_type);
    pkt.in_scale_b_datatype = static_cast<uint8_t>(spec.scale_type);

    pkt.in_scale_a = broadcast_scale_4g(raw_scale_a, spec.scale_bytes);
    pkt.in_scale_b = broadcast_scale_4g(raw_scale_b, spec.scale_bytes);

    if (spec.has_hif4_meta) {
        pkt.in_hif4_e1_a = raw_e1_a;
        pkt.in_hif4_e1_b = raw_e1_b;
        pkt.in_hif4_e2_a = raw_e2_a;
        pkt.in_hif4_e2_b = raw_e2_b;
    }

    pkt.in_last = is_last ? 1u : 0u;
    return pkt;
}

}  // namespace dp_eval

#endif  // DP_TOP_PACKER_HPP
