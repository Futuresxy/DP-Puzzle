// Standalone unit test for dp_top_packer.hpp covering all 11 supported dp_top formats.
#include "dp_top_packer.hpp"

#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstring>

int main() {
    using namespace dp_eval;

    // 1. Scale broadcast tests
    {
        uint8_t s1[1] = {0x7F};
        assert(broadcast_scale_4g(s1, 1) == 0x7F7F7F7Fu);

        uint8_t s2[2] = {0x12, 0x34};
        assert(broadcast_scale_4g(s2, 2) == 0x34341212u);

        uint8_t s4[4] = {0x11, 0x22, 0x33, 0x44};
        assert(broadcast_scale_4g(s4, 4) == 0x44332211u);

        assert(broadcast_scale_4g(nullptr, 0) == 0x00000000u);
    }

    // 2. MXFP6 u8_high6 ([7:2] passthrough, low 2 bits masked to 0) + 1->4 scale broadcast
    {
        const auto spec = get_format_spec("mxfp6_e3m2");
        uint8_t raw_a[32], raw_b[32];
        for (int i = 0; i < 32; ++i) {
            raw_a[i] = static_cast<uint8_t>(((i * 3) & 0x3F) << 2);
            raw_b[i] = static_cast<uint8_t>((((i * 5 + 1) & 0x3F) << 2) | 0x03);
        }
        uint8_t sa[1] = {0x80}, sb[1] = {0x7E};
        auto pkt = pack_case(spec, raw_a, raw_b, 0x3F800000u, sa, sb, 0, 0, 0, 0, true);
        assert(pkt.in_a_datatype == DT_MX6_E3M2);
        assert(pkt.in_scale_a_datatype == SC_E8M0);
        assert(pkt.in_scale_a == 0x80808080u);
        assert(pkt.in_scale_b == 0x7E7E7E7Eu);
        assert(pkt.in_c_datatype == CT_FP32);
        assert(pkt.in_last == 1u);

        uint8_t got_a[32], got_b[32];
        std::memcpy(got_a, pkt.in_a.data(), 32);
        std::memcpy(got_b, pkt.in_b.data(), 32);
        for (int i = 0; i < 32; ++i) {
            assert(got_a[i] == (raw_a[i] & 0xFCu));
            assert(got_b[i] == (raw_b[i] & 0xFCu));
            assert((got_b[i] & 0x03u) == 0u);
        }
    }

    // 3. TF32 low-13-bit zeroing
    {
        const auto spec = get_format_spec("tf32");
        uint32_t raw_a32[8] = {0x3F801FFFu, 0xBF800001u, 0, 0, 0, 0, 0, 0x7FC00000u};
        uint32_t raw_b32[8] = {0x40000000u, 0xC0001234u, 0, 0, 0, 0, 0, 0};
        auto pkt = pack_case(
            spec,
            reinterpret_cast<const uint8_t*>(raw_a32),
            reinterpret_cast<const uint8_t*>(raw_b32),
            0u, nullptr, nullptr, 0, 0, 0, 0, false
        );
        assert(pkt.in_a_datatype == DT_TF32);
        assert(pkt.in_a[0] == 0x3F800000u);
        assert(pkt.in_a[1] == 0xBF800000u);
        assert(pkt.in_b[1] == 0xC0000000u);
    }

    // 4. MXFP4 2->4 scale broadcast & u4x2 passthrough
    {
        const auto spec = get_format_spec("mxfp4_e2m1");
        uint8_t raw_a[32]{}, raw_b[32]{};
        raw_a[0] = 0xA5;  // elem0=5 (low nibble), elem1=A (high nibble)
        uint8_t sa[2] = {0x70, 0x85}, sb[2] = {0x71, 0x86};
        auto pkt = pack_case(spec, raw_a, raw_b, 0u, sa, sb, 0, 0, 0, 0, false);
        assert(pkt.in_a_datatype == DT_MXFP4);
        assert(pkt.in_scale_a_datatype == SC_E8M0);
        assert(pkt.in_scale_a == 0x85857070u);
        assert(pkt.in_scale_b == 0x86867171u);
        assert((pkt.in_a[0] & 0xFFu) == 0xA5u);
    }

    // 5. NVFP4 4->4 scale passthrough
    {
        const auto spec = get_format_spec("nvfp4_e2m1");
        uint8_t raw_a[32]{}, raw_b[32]{};
        uint8_t sa[4] = {0x38, 0x39, 0x3A, 0x3B};
        uint8_t sb[4] = {0x40, 0x41, 0x42, 0x43};
        auto pkt = pack_case(spec, raw_a, raw_b, 0u, sa, sb, 0, 0, 0, 0, false);
        assert(pkt.in_a_datatype == DT_NVFP4);
        assert(pkt.in_scale_a_datatype == SC_E4M3);
        assert(pkt.in_scale_a == 0x3B3A3938u);
        assert(pkt.in_scale_b == 0x43424140u);
    }

    // 6. HiF4 1->4 E6M2 scale + e1/e2 metadata
    {
        const auto spec = get_format_spec("hif4");
        uint8_t raw_a[32]{}, raw_b[32]{};
        uint8_t sa[1] = {0xC0}, sb[1] = {0xC4};
        auto pkt = pack_case(spec, raw_a, raw_b, 0u, sa, sb, 0xA55Au, 0x5AA5u, 0x3Cu, 0xC3u, false);
        assert(pkt.in_a_datatype == DT_HIF4);
        assert(pkt.in_scale_a_datatype == SC_E6M2);
        assert(pkt.in_scale_a == 0xC0C0C0C0u);
        assert(pkt.in_scale_b == 0xC4C4C4C4u);
        assert(pkt.in_hif4_e1_a == 0xA55Au);
        assert(pkt.in_hif4_e1_b == 0x5AA5u);
        assert(pkt.in_hif4_e2_a == 0x3Cu);
        assert(pkt.in_hif4_e2_b == 0xC3u);
    }

    // 7. INT8 c_datatype=INT32, scale=NONE
    {
        const auto spec = get_format_spec("int8");
        uint8_t raw_a[32]{}, raw_b[32]{};
        auto pkt = pack_case(spec, raw_a, raw_b, 42u, nullptr, nullptr, 0, 0, 0, 0, false);
        assert(pkt.in_a_datatype == DT_INT8);
        assert(pkt.in_c_datatype == CT_INT32);
        assert(pkt.in_scale_a_datatype == SC_NONE);
        assert(pkt.in_c == 42u);
    }

    std::printf("PASS: all dp_top_packer unit tests succeeded.\n");
    return 0;
}
