// Exact mathematical Golden generator for all 12 DP formats.
// Compile: g++ -O3 -std=c++20 golden_mpfr.cpp -lmpfr -lgmp -o golden_mpfr
#include <mpfr.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

namespace fs = std::filesystem;

// Finite products lie on the 2^-286 lattice and have magnitude below 2^286.
// With K <= 256 and FP32 C, every partial sum fits in 581 significant bits.
static constexpr mpfr_prec_t PREC = 1024;

static void add_exact(mpfr_ptr sum, mpfr_srcptr term, const std::string &label,
                      size_t sample, int term_index, const char *accumulator) {
    if (mpfr_add(sum, sum, term, MPFR_RNDN) != 0) {
        std::cerr << label << " sample " << sample << " term " << term_index
                  << ": inexact " << accumulator << " at " << PREC << " bits\n";
        std::exit(1);
    }
}

template <typename T>
std::vector<T> read_bin(const fs::path &p) {
    std::ifstream ifs(p, std::ios::binary | std::ios::ate);
    if (!ifs) {
        std::cerr << "Failed to open " << p << "\n";
        std::exit(1);
    }
    size_t sz = static_cast<size_t>(ifs.tellg());
    ifs.seekg(0, std::ios::beg);
    std::vector<T> buf(sz / sizeof(T));
    if (sz > 0) ifs.read(reinterpret_cast<char *>(buf.data()), sz);
    return buf;
}

template <typename T>
void write_bin(const fs::path &p, const std::vector<T> &buf) {
    fs::create_directories(p.parent_path());
    std::ofstream ofs(p, std::ios::binary);
    if (!ofs) {
        std::cerr << "Failed to write " << p << "\n";
        std::exit(1);
    }
    if (!buf.empty()) ofs.write(reinterpret_cast<const char *>(buf.data()), buf.size() * sizeof(T));
}

// Decode generic IEEE-like small float into MPFR
static void decode_small_fp(mpfr_t out, uint32_t code, int eb, int sb, bool has_inf, bool has_nan) {
    int sign = (code >> (eb + sb)) & 1;
    uint32_t all_e = (1u << eb) - 1u;
    uint32_t max_f = (1u << sb) - 1u;
    uint32_t e = (code >> sb) & all_e;
    uint32_t f = code & max_f;
    int bias = (1 << (eb - 1)) - 1;

    if (has_nan && !has_inf) {
        if (e == all_e && f == max_f) { mpfr_set_nan(out); return; }
    } else if (has_inf) {
        if (e == all_e) {
            if (f != 0) mpfr_set_nan(out);
            else mpfr_set_inf(out, sign ? -1 : 1);
            return;
        }
    }
    if (e == 0) {
        if (f == 0) {
            mpfr_set_zero(out, sign ? -1 : 1);
        } else {
            mpfr_set_ui_2exp(out, f, 1 - bias - sb, MPFR_RNDN);
            if (sign) mpfr_neg(out, out, MPFR_RNDN);
        }
    } else {
        uint32_t sig = (1u << sb) | f;
        mpfr_set_ui_2exp(out, sig, static_cast<int>(e) - bias - sb, MPFR_RNDN);
        if (sign) mpfr_neg(out, out, MPFR_RNDN);
    }
}

static void decode_ue8m0(mpfr_t out, uint8_t code) {
    if (code == 0xFF) {
        mpfr_set_nan(out);
    } else {
        mpfr_set_ui_2exp(out, 1u, static_cast<int>(code) - 127, MPFR_RNDN);
    }
}

static void decode_ue4m3(mpfr_t out, uint8_t code) {
    // Unsigned / positive E4M3 (bit7 expected 0; 0x7F or 0xFF = NaN)
    uint8_t c7 = code & 0x7F;
    if (c7 == 0x7F) {
        mpfr_set_nan(out);
        return;
    }
    uint32_t e = (c7 >> 3) & 0xF;
    uint32_t f = c7 & 0x7;
    if (e == 0) {
        if (f == 0) mpfr_set_zero(out, 1);
        else mpfr_set_ui_2exp(out, f, 1 - 7 - 3, MPFR_RNDN);
    } else {
        mpfr_set_ui_2exp(out, (8u | f), static_cast<int>(e) - 7 - 3, MPFR_RNDN);
    }
}

static void decode_hif4_e6m2(mpfr_t out, uint8_t code) {
    if (code == 0xFF) {
        mpfr_set_nan(out);
        return;
    }
    int e = static_cast<int>(code >> 2) - 48;
    uint32_t m = code & 0x3;
    // (1 + m/4) * 2^e = (4 + m) * 2^(e - 2)
    mpfr_set_ui_2exp(out, 4u + m, e - 2, MPFR_RNDN);
}

static void decode_hif4_elem(mpfr_t out, uint8_t nib, int e1, int e2) {
    int sign = (nib >> 3) & 1;
    uint32_t mag = nib & 0x7;
    if (mag == 0) {
        mpfr_set_zero(out, sign ? -1 : 1);
    } else {
        // mag * 2^(-2 + e1 + e2)
        mpfr_set_ui_2exp(out, mag, -2 + e1 + e2, MPFR_RNDN);
        if (sign) mpfr_neg(out, out, MPFR_RNDN);
    }
}

static void run_float_format(
    const fs::path &in_dir,
    const fs::path &out_dir,
    const std::string &fmt,
    const std::string &label
) {
    auto c_init = read_bin<float>(in_dir / "c_init.bin");
    size_t N = c_init.size();

    std::vector<double> g_fp64(N);
    std::vector<float> g_fp32(N);
    std::vector<double> g_abs_sum(N);

    // Load format-specific buffers & auto-detect native K from a_data.bin size
    std::vector<uint32_t> a32, b32;
    std::vector<uint16_t> a16, b16;
    std::vector<uint8_t> a8, b8, sa, sb, a_e1, b_e1, a_e2, b_e2;

    int K = 0, block_size = 0;
    size_t bytes_per_vec = 0, e1_bytes = 0, e2_bytes = 0;

    if (fmt == "tf32") {
        a32 = read_bin<uint32_t>(in_dir / "a_data.bin");
        b32 = read_bin<uint32_t>(in_dir / "b_data.bin");
        K = static_cast<int>(a32.size() / N);
    } else if (fmt == "fp16" || fmt == "bf16") {
        a16 = read_bin<uint16_t>(in_dir / "a_data.bin");
        b16 = read_bin<uint16_t>(in_dir / "b_data.bin");
        K = static_cast<int>(a16.size() / N);
    } else if (fmt == "mxfp8_e4m3" || fmt == "mxfp8_e5m2" || fmt == "mxfp6_e3m2" || fmt == "mxfp6_e2m3") {
        block_size = 32;
        a8 = read_bin<uint8_t>(in_dir / "a_data.bin");
        b8 = read_bin<uint8_t>(in_dir / "b_data.bin");
        sa = read_bin<uint8_t>(in_dir / "a_scale.bin");
        sb = read_bin<uint8_t>(in_dir / "b_scale.bin");
        K = static_cast<int>(a8.size() / N);
    } else if (fmt == "mxfp4_e2m1") {
        block_size = 32;
        a8 = read_bin<uint8_t>(in_dir / "a_data.bin");
        b8 = read_bin<uint8_t>(in_dir / "b_data.bin");
        sa = read_bin<uint8_t>(in_dir / "a_scale.bin");
        sb = read_bin<uint8_t>(in_dir / "b_scale.bin");
        bytes_per_vec = a8.size() / N;
        K = static_cast<int>(bytes_per_vec * 2);
    } else if (fmt == "nvfp4_e2m1") {
        block_size = 16;
        a8 = read_bin<uint8_t>(in_dir / "a_data.bin");
        b8 = read_bin<uint8_t>(in_dir / "b_data.bin");
        sa = read_bin<uint8_t>(in_dir / "a_scale.bin");
        sb = read_bin<uint8_t>(in_dir / "b_scale.bin");
        bytes_per_vec = a8.size() / N;
        K = static_cast<int>(bytes_per_vec * 2);
    } else if (fmt == "hif4") {
        block_size = 64;
        a8 = read_bin<uint8_t>(in_dir / "a_data.bin");
        b8 = read_bin<uint8_t>(in_dir / "b_data.bin");
        sa = read_bin<uint8_t>(in_dir / "a_scale.bin");
        sb = read_bin<uint8_t>(in_dir / "b_scale.bin");
        a_e1 = read_bin<uint8_t>(in_dir / "a_e1.bin");
        b_e1 = read_bin<uint8_t>(in_dir / "b_e1.bin");
        a_e2 = read_bin<uint8_t>(in_dir / "a_e2.bin");
        b_e2 = read_bin<uint8_t>(in_dir / "b_e2.bin");
        bytes_per_vec = a8.size() / N;
        K = static_cast<int>(bytes_per_vec * 2);
        e1_bytes = a_e1.size() / N;
        e2_bytes = a_e2.size() / N;
    } else {
        std::cerr << "Unknown float format: " << fmt << "\n";
        std::exit(1);
    }

    mpfr_t acc, abs_acc, va, vb, prod, tmp_s, cv;
    mpfr_inits2(PREC, acc, abs_acc, va, vb, prod, tmp_s, cv, (mpfr_ptr)0);

    int nb = (block_size > 0) ? ((K + block_size - 1) / block_size) : 0;

    for (size_t i = 0; i < N; ++i) {
        mpfr_set_zero(acc, 1);
        mpfr_set_zero(abs_acc, 1);
        bool all_neg_zero = true;

        for (int k = 0; k < K; ++k) {
            if (fmt == "tf32") {
                float fa, fb;
                uint32_t ua = a32[i * K + k], ub = b32[i * K + k];
                std::memcpy(&fa, &ua, 4); std::memcpy(&fb, &ub, 4);
                mpfr_set_flt(va, fa, MPFR_RNDN);
                mpfr_set_flt(vb, fb, MPFR_RNDN);
            } else if (fmt == "fp16") {
                decode_small_fp(va, a16[i * K + k], 5, 10, true, true);
                decode_small_fp(vb, b16[i * K + k], 5, 10, true, true);
            } else if (fmt == "bf16") {
                float fa, fb;
                uint32_t ua = static_cast<uint32_t>(a16[i * K + k]) << 16;
                uint32_t ub = static_cast<uint32_t>(b16[i * K + k]) << 16;
                std::memcpy(&fa, &ua, 4); std::memcpy(&fb, &ub, 4);
                mpfr_set_flt(va, fa, MPFR_RNDN);
                mpfr_set_flt(vb, fb, MPFR_RNDN);
            } else if (fmt == "mxfp8_e4m3") {
                int blk = k / 32;
                decode_small_fp(va, a8[i * K + k], 4, 3, false, true);
                decode_small_fp(vb, b8[i * K + k], 4, 3, false, true);
                decode_ue8m0(tmp_s, sa[i * nb + blk]); mpfr_mul(va, va, tmp_s, MPFR_RNDN);
                decode_ue8m0(tmp_s, sb[i * nb + blk]); mpfr_mul(vb, vb, tmp_s, MPFR_RNDN);
            } else if (fmt == "mxfp8_e5m2") {
                int blk = k / 32;
                decode_small_fp(va, a8[i * K + k], 5, 2, true, true);
                decode_small_fp(vb, b8[i * K + k], 5, 2, true, true);
                decode_ue8m0(tmp_s, sa[i * nb + blk]); mpfr_mul(va, va, tmp_s, MPFR_RNDN);
                decode_ue8m0(tmp_s, sb[i * nb + blk]); mpfr_mul(vb, vb, tmp_s, MPFR_RNDN);
            } else if (fmt == "mxfp6_e3m2") {
                int blk = k / 32;
                decode_small_fp(va, (a8[i * K + k] >> 2) & 0x3F, 3, 2, false, false);
                decode_small_fp(vb, (b8[i * K + k] >> 2) & 0x3F, 3, 2, false, false);
                decode_ue8m0(tmp_s, sa[i * nb + blk]); mpfr_mul(va, va, tmp_s, MPFR_RNDN);
                decode_ue8m0(tmp_s, sb[i * nb + blk]); mpfr_mul(vb, vb, tmp_s, MPFR_RNDN);
            } else if (fmt == "mxfp6_e2m3") {
                int blk = k / 32;
                decode_small_fp(va, (a8[i * K + k] >> 2) & 0x3F, 2, 3, false, false);
                decode_small_fp(vb, (b8[i * K + k] >> 2) & 0x3F, 2, 3, false, false);
                decode_ue8m0(tmp_s, sa[i * nb + blk]); mpfr_mul(va, va, tmp_s, MPFR_RNDN);
                decode_ue8m0(tmp_s, sb[i * nb + blk]); mpfr_mul(vb, vb, tmp_s, MPFR_RNDN);
            } else if (fmt == "mxfp4_e2m1") {
                uint8_t byte_a = a8[i * bytes_per_vec + (k >> 1)];
                uint8_t byte_b = b8[i * bytes_per_vec + (k >> 1)];
                uint8_t na = (k & 1) ? (byte_a >> 4) : (byte_a & 0xF);
                uint8_t nb_c = (k & 1) ? (byte_b >> 4) : (byte_b & 0xF);
                int blk = k / 32;
                decode_small_fp(va, na, 2, 1, false, false);
                decode_small_fp(vb, nb_c, 2, 1, false, false);
                decode_ue8m0(tmp_s, sa[i * nb + blk]); mpfr_mul(va, va, tmp_s, MPFR_RNDN);
                decode_ue8m0(tmp_s, sb[i * nb + blk]); mpfr_mul(vb, vb, tmp_s, MPFR_RNDN);
            } else if (fmt == "nvfp4_e2m1") {
                uint8_t byte_a = a8[i * bytes_per_vec + (k >> 1)];
                uint8_t byte_b = b8[i * bytes_per_vec + (k >> 1)];
                uint8_t na = (k & 1) ? (byte_a >> 4) : (byte_a & 0xF);
                uint8_t nb_c = (k & 1) ? (byte_b >> 4) : (byte_b & 0xF);
                int blk = k / 16;
                decode_small_fp(va, na, 2, 1, false, false);
                decode_small_fp(vb, nb_c, 2, 1, false, false);
                decode_ue4m3(tmp_s, sa[i * nb + blk]); mpfr_mul(va, va, tmp_s, MPFR_RNDN);
                decode_ue4m3(tmp_s, sb[i * nb + blk]); mpfr_mul(vb, vb, tmp_s, MPFR_RNDN);
            } else if (fmt == "hif4") {
                uint8_t byte_a = a8[i * bytes_per_vec + (k >> 1)];
                uint8_t byte_b = b8[i * bytes_per_vec + (k >> 1)];
                uint8_t na = (k & 1) ? (byte_a >> 4) : (byte_a & 0xF);
                uint8_t nb_c = (k & 1) ? (byte_b >> 4) : (byte_b & 0xF);
                int j1 = k >> 2;
                int j2 = k >> 3;
                int e1a = (a_e1[i * e1_bytes + (j1 >> 3)] >> (j1 & 7)) & 1;
                int e1b = (b_e1[i * e1_bytes + (j1 >> 3)] >> (j1 & 7)) & 1;
                int e2a = (a_e2[i * e2_bytes + (j2 >> 3)] >> (j2 & 7)) & 1;
                int e2b = (b_e2[i * e2_bytes + (j2 >> 3)] >> (j2 & 7)) & 1;
                int blk = k / 64;
                decode_hif4_elem(va, na, e1a, e2a);
                decode_hif4_elem(vb, nb_c, e1b, e2b);
                decode_hif4_e6m2(tmp_s, sa[i * nb + blk]); mpfr_mul(va, va, tmp_s, MPFR_RNDN);
                decode_hif4_e6m2(tmp_s, sb[i * nb + blk]); mpfr_mul(vb, vb, tmp_s, MPFR_RNDN);
            }
            mpfr_mul(prod, va, vb, MPFR_RNDN);
            if (!(mpfr_zero_p(prod) && mpfr_signbit(prod) != 0)) {
                all_neg_zero = false;
            }
            add_exact(acc, prod, label, i, k, "dot product");
            mpfr_abs(prod, prod, MPFR_RNDN);
            add_exact(abs_acc, prod, label, i, k, "sum of magnitudes");
        }

        // Add C_init
        mpfr_set_flt(cv, c_init[i], MPFR_RNDN);
        if (!(mpfr_zero_p(cv) && mpfr_signbit(cv) != 0)) {
            all_neg_zero = false;
        }
        add_exact(acc, cv, label, i, K, "dot product plus C");
        if (mpfr_zero_p(acc) && all_neg_zero) {
            mpfr_set_zero(acc, -1);
        }
        mpfr_abs(cv, cv, MPFR_RNDN);
        add_exact(abs_acc, cv, label, i, K, "sum of magnitudes plus |C|");

        g_fp64[i] = mpfr_get_d(acc, MPFR_RNDN);
        g_fp32[i] = mpfr_get_flt(acc, MPFR_RNDN);
        g_abs_sum[i] = mpfr_get_d(abs_acc, MPFR_RNDN);
    }

    mpfr_clears(acc, abs_acc, va, vb, prod, tmp_s, cv, (mpfr_ptr)0);

    write_bin(out_dir / "golden_fp64.bin", g_fp64);
    write_bin(out_dir / "golden_rne_fp32.bin", g_fp32);
    write_bin(out_dir / "golden_abs_sum_fp64.bin", g_abs_sum);

    size_t n_nan = 0, n_inf = 0;
    for (float v : g_fp32) {
        if (std::isnan(v)) ++n_nan;
        else if (std::isinf(v)) ++n_inf;
    }
    std::printf("  [%-16s] K=%3d N=%6zu | NaN=%4zu | Inf=%4zu -> saved\n", label.c_str(), K, N, n_nan, n_inf);
}

static void run_int_format(
    const fs::path &in_dir,
    const fs::path &out_dir,
    const std::string &fmt,
    const std::string &label
) {
    auto c_init = read_bin<int32_t>(in_dir / "c_init.bin");
    size_t N = c_init.size();
    std::vector<int32_t> out(N);
    int K = 0;

    if (fmt == "int8") {
        auto a = read_bin<int8_t>(in_dir / "a_data.bin");
        auto b = read_bin<int8_t>(in_dir / "b_data.bin");
        K = static_cast<int>(a.size() / N);
        for (size_t i = 0; i < N; ++i) {
            int64_t acc = c_init[i];
            for (int k = 0; k < K; ++k) acc += static_cast<int64_t>(a[i * K + k]) * static_cast<int64_t>(b[i * K + k]);
            out[i] = static_cast<int32_t>(acc);
        }
    } else {
        auto a = read_bin<uint8_t>(in_dir / "a_data.bin");
        auto b = read_bin<uint8_t>(in_dir / "b_data.bin");
        K = static_cast<int>(a.size() / N);
        for (size_t i = 0; i < N; ++i) {
            int64_t acc = c_init[i];
            for (int k = 0; k < K; ++k) acc += static_cast<int64_t>(a[i * K + k]) * static_cast<int64_t>(b[i * K + k]);
            out[i] = static_cast<int32_t>(acc);
        }
    }
    write_bin(out_dir / "golden_int32.bin", out);
    std::printf("  [%-16s] K=%3d N=%6zu | exact int32 -> saved\n", label.c_str(), K, N);
}

static std::string strip_k_suffix(const std::string &name) {
    size_t pos = name.rfind("_K");
    if (pos != std::string::npos && pos + 2 < name.size()) {
        bool all_digits = true;
        for (size_t i = pos + 2; i < name.size(); ++i) {
            if (name[i] < '0' || name[i] > '9') { all_digits = false; break; }
        }
        if (all_digits) return name.substr(0, pos);
    }
    return name;
}

int main(int argc, char **argv) {
    fs::path base = "/home/songxy/workspace/DP-Puzzel/test/testdata_arch";
    fs::path data_root = base / "data/dataset_v1";
    fs::path golden_root = base / "golden/dataset_v1";

    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        if (a == "--data-root" && i + 1 < argc) {
            data_root = argv[++i];
        } else if (a == "--golden-root" && i + 1 < argc) {
            golden_root = argv[++i];
        } else {
            std::cerr << "Usage: golden_mpfr [--data-root <dir>] [--golden-root <dir>]\n";
            return 2;
        }
    }

    // Discover either 1-level (<data_root>/<fmt>/) or 2-level (<data_root>/<fmt>/K<K>/) datasets
    struct DatasetJob {
        fs::path in_dir;
        fs::path rel_path;
        std::string fmt;
        std::string label;
    };
    std::vector<DatasetJob> jobs;
    for (const auto &entry : fs::directory_iterator(data_root)) {
        if (!entry.is_directory()) continue;
        if (fs::exists(entry.path() / "c_init.bin")) {
            std::string name = entry.path().filename().string();
            jobs.push_back({entry.path(), fs::path(name), strip_k_suffix(name), name});
        } else {
            std::string fmt_name = entry.path().filename().string();
            for (const auto &sub : fs::directory_iterator(entry.path())) {
                if (sub.is_directory() && fs::exists(sub.path() / "c_init.bin")) {
                    std::string k_dir = sub.path().filename().string();
                    fs::path rel = fs::path(fmt_name) / k_dir;
                    jobs.push_back({sub.path(), rel, fmt_name, rel.string()});
                }
            }
        }
    }
    std::sort(jobs.begin(), jobs.end(), [](const DatasetJob &a, const DatasetJob &b) {
        return a.label < b.label;
    });

    std::printf("[golden_mpfr] Computing %ld-bit MPFR exact golden references (%zu datasets)...\n",
                static_cast<long>(PREC), jobs.size());
    for (const auto &job : jobs) {
        fs::path out_dir = golden_root / job.rel_path;
        if (job.fmt == "int8" || job.fmt == "uint8") {
            run_int_format(job.in_dir, out_dir, job.fmt, job.label);
        } else {
            run_float_format(job.in_dir, out_dir, job.fmt, job.label);
        }
    }
    std::printf("[golden_mpfr] All %zu datasets done!\n", jobs.size());
    return 0;
}
