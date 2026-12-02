// High-throughput Verilator C++ harness for dp_top binary-dataset evaluation.
// Supports both 4-group dataset_v1 and arbitrary native-K (1..16 groups) datasets
// such as dataset_power_multik_v1, drives Vdp_top at II=1 with full L=8 protocol
// checks, optionally poisons inactive extension ports with 0xFF, and dumps raw outputs.

#include "Vdp_top.h"
#include "verilated.h"
#include "dp_top_packer.hpp"

#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <string>
#include <type_traits>
#include <vector>

#ifndef DP_TOTAL_GROUPS
#define DP_TOTAL_GROUPS 4
#endif

#ifndef DP_HIF4_GROUPS
#define DP_HIF4_GROUPS 4
#endif

namespace fs = std::filesystem;

namespace {

constexpr int DP_LATENCY = 8;
constexpr int TOTAL_GROUPS = DP_TOTAL_GROUPS;
constexpr int HIF4_GROUPS = DP_HIF4_GROUPS;

// Generic Verilator port helpers supporting scalar (u8/u16/u32/u64) and VlWide<N>
template <typename PortT>
void clear_port(PortT& port) {
    if constexpr (std::is_integral_v<std::decay_t<PortT>>) {
        port = 0;
    } else {
        for (size_t i = 0; i < std::decay_t<PortT>::Words; ++i) {
            port[i] = 0;
        }
    }
}

template <typename PortT>
void write_port_words(PortT& port, const uint32_t* words, size_t n_words) {
    if constexpr (std::is_integral_v<std::decay_t<PortT>>) {
        uint64_t v = (n_words > 0) ? static_cast<uint64_t>(words[0]) : 0ull;
        if (n_words > 1) {
            v |= (static_cast<uint64_t>(words[1]) << 32);
        }
        port = static_cast<std::decay_t<PortT>>(v);
    } else {
        for (size_t i = 0; i < std::decay_t<PortT>::Words; ++i) {
            port[i] = (i < n_words) ? words[i] : 0u;
        }
    }
}

template <typename T>
std::vector<T> read_bin_file(const fs::path& path) {
    std::ifstream ifs(path, std::ios::binary | std::ios::ate);
    if (!ifs) {
        std::cerr << "[ERROR] Cannot open input file: " << path << "\n";
        std::exit(2);
    }
    const std::streamsize sz = ifs.tellg();
    if (sz < 0 || (static_cast<size_t>(sz) % sizeof(T)) != 0) {
        std::cerr << "[ERROR] Invalid file size (" << sz << " bytes) for " << path << "\n";
        std::exit(2);
    }
    ifs.seekg(0, std::ios::beg);
    std::vector<T> buf(static_cast<size_t>(sz) / sizeof(T));
    if (sz > 0 && !ifs.read(reinterpret_cast<char*>(buf.data()), sz)) {
        std::cerr << "[ERROR] Failed reading " << path << "\n";
        std::exit(2);
    }
    return buf;
}

template <typename T>
void write_bin_file(const fs::path& path, const std::vector<T>& data) {
    fs::create_directories(path.parent_path());
    std::ofstream ofs(path, std::ios::binary);
    if (!ofs) {
        std::cerr << "[ERROR] Cannot open output file: " << path << "\n";
        std::exit(2);
    }
    if (!data.empty()) {
        ofs.write(reinterpret_cast<const char*>(data.data()),
                  static_cast<std::streamsize>(data.size() * sizeof(T)));
    }
    if (!ofs) {
        std::cerr << "[ERROR] Failed writing " << path << "\n";
        std::exit(2);
    }
}

size_t groups_per_scale_block(const dp_eval::FormatSpec& spec) {
    if (spec.scale_type == dp_eval::SC_NONE) return 0;
    if (spec.dt == dp_eval::DT_NVFP4) return 1;      // 16 elems = 1 group
    if (spec.dt == dp_eval::DT_MXFP4) return 2;      // 32 elems = 2 groups
    return 4;                                         // MXFP8/6 (32 elems) & HiF4 (64 elems) = 4 groups
}

size_t expected_scale_bytes(const dp_eval::FormatSpec& spec, size_t dataset_groups) {
    const size_t gpb = groups_per_scale_block(spec);
    if (gpb == 0) return 0;
    return (dataset_groups + gpb - 1) / gpb;
}

uint8_t unit_scale_byte_for(dp_eval::ScaleType st) {
    if (st == dp_eval::SC_E8M0) return 0x7Fu;
    if (st == dp_eval::SC_E4M3) return 0x38u;
    if (st == dp_eval::SC_E6M2) return 0xC0u;
    return 0x00u;
}

void drive_idle(Vdp_top* dut) {
    dut->in_a_valid = 0;
    dut->in_b_valid = 0;
    dut->in_c_valid = 0;
    dut->in_last = 0;
}

void pack_payload_group(
    const dp_eval::FormatSpec& spec,
    const uint8_t* raw_8b,
    uint32_t& w0,
    uint32_t& w1
) {
    uint8_t buf[8];
    if (spec.mask_mxfp6_low2) {
        for (int i = 0; i < 8; ++i) buf[i] = static_cast<uint8_t>(raw_8b[i] & 0xFCu);
    } else {
        std::memcpy(buf, raw_8b, 8);
    }
    std::memcpy(&w0, buf, 4);
    std::memcpy(&w1, buf + 4, 4);
    if (spec.dt == dp_eval::DT_TF32) {
        w0 &= 0xFFFFE000u;
        w1 &= 0xFFFFE000u;
    }
}

void drive_case(
    Vdp_top* dut,
    const dp_eval::FormatSpec& spec,
    size_t dataset_groups,
    bool poison_inactive,
    const uint8_t* raw_a,
    const uint8_t* raw_b,
    uint32_t raw_c,
    const uint8_t* raw_sa,
    const uint8_t* raw_sb,
    const uint8_t* raw_e1a,
    const uint8_t* raw_e1b,
    size_t e1_bytes,
    const uint8_t* raw_e2a,
    const uint8_t* raw_e2b,
    size_t e2_bytes,
    bool is_last
) {
    dut->in_a_valid = 1;
    dut->in_b_valid = 1;
    dut->in_c_valid = 1;

    // 1. Pack in_a / in_b across TOTAL_GROUPS (2 uint32 words per group)
    uint32_t a_words[TOTAL_GROUPS * 2];
    uint32_t b_words[TOTAL_GROUPS * 2];
    const uint8_t dt = static_cast<uint8_t>(spec.dt);
    const uint32_t ext_neg_zero_word =
        (dt >= 7 && dt <= 9) ? 0x88888888u :  // FP4 nibbles: -0.0
        (dt >= 3 && dt <= 6) ? 0x80808080u :  // FP8/6 bytes: -0.0
                               0x00000000u;

    for (size_t g = 0; g < static_cast<size_t>(TOTAL_GROUPS); ++g) {
        if (g < dataset_groups) {
            pack_payload_group(spec, raw_a + g * 8, a_words[2 * g], a_words[2 * g + 1]);
            pack_payload_group(spec, raw_b + g * 8, b_words[2 * g], b_words[2 * g + 1]);
        } else if (poison_inactive) {
            a_words[2 * g] = 0xFFFFFFFFu;
            a_words[2 * g + 1] = 0xFFFFFFFFu;
            b_words[2 * g] = 0xFFFFFFFFu;
            b_words[2 * g + 1] = 0xFFFFFFFFu;
        } else {
            a_words[2 * g] = ext_neg_zero_word;
            a_words[2 * g + 1] = ext_neg_zero_word;
            b_words[2 * g] = 0u;
            b_words[2 * g + 1] = 0u;
        }
    }
    write_port_words(dut->in_a, a_words, TOTAL_GROUPS * 2);
    write_port_words(dut->in_b, b_words, TOTAL_GROUPS * 2);

    // 2. Pack per-group scale bytes across TOTAL_GROUPS
    constexpr size_t SCALE_WORDS = (TOTAL_GROUPS + 3) / 4;
    uint8_t sa_bytes[SCALE_WORDS * 4];
    uint8_t sb_bytes[SCALE_WORDS * 4];
    std::memset(sa_bytes, 0, sizeof(sa_bytes));
    std::memset(sb_bytes, 0, sizeof(sb_bytes));
    const size_t gpb = groups_per_scale_block(spec);
    const uint8_t unit_sc = unit_scale_byte_for(spec.scale_type);

    for (size_t g = 0; g < static_cast<size_t>(TOTAL_GROUPS); ++g) {
        if (g < dataset_groups) {
            if (gpb > 0) {
                const size_t blk = g / gpb;
                sa_bytes[g] = raw_sa[blk];
                sb_bytes[g] = raw_sb[blk];
            } else {
                sa_bytes[g] = 0u;
                sb_bytes[g] = 0u;
            }
        } else if (poison_inactive) {
            sa_bytes[g] = 0xFFu;
            sb_bytes[g] = 0xFFu;
        } else {
            sa_bytes[g] = unit_sc;
            sb_bytes[g] = unit_sc;
        }
    }
    uint32_t sa_words[SCALE_WORDS];
    uint32_t sb_words[SCALE_WORDS];
    std::memcpy(sa_words, sa_bytes, sizeof(sa_words));
    std::memcpy(sb_words, sb_bytes, sizeof(sb_words));
    write_port_words(dut->in_scale_a, sa_words, SCALE_WORDS);
    write_port_words(dut->in_scale_b, sb_words, SCALE_WORDS);

    // 3. Pack HiF4 metadata (4 bits/group e1, 2 bits/group e2 across HIF4_GROUPS)
    if (HIF4_GROUPS > 0) {
        uint8_t e1a_buf[8] = {0};
        uint8_t e1b_buf[8] = {0};
        uint8_t e2a_buf[4] = {0};
        uint8_t e2b_buf[4] = {0};
        if (spec.has_hif4_meta) {
            if (e1_bytes > 0) {
                std::memcpy(e1a_buf, raw_e1a, e1_bytes);
                std::memcpy(e1b_buf, raw_e1b, e1_bytes);
            }
            if (e2_bytes > 0) {
                std::memcpy(e2a_buf, raw_e2a, e2_bytes);
                std::memcpy(e2b_buf, raw_e2b, e2_bytes);
            }
        } else if (poison_inactive) {
            // Non-HiF4 formats: poison inactive upper HiF4 slots if any
            for (size_t g = dataset_groups; g < static_cast<size_t>(HIF4_GROUPS); ++g) {
                e1a_buf[g >> 1] |= static_cast<uint8_t>(0xFu << ((g & 1) * 4));
                e1b_buf[g >> 1] |= static_cast<uint8_t>(0xFu << ((g & 1) * 4));
                e2a_buf[g >> 2] |= static_cast<uint8_t>(0x3u << ((g & 3) * 2));
                e2b_buf[g >> 2] |= static_cast<uint8_t>(0x3u << ((g & 3) * 2));
            }
        }
        uint32_t e1a_words[2], e1b_words[2], e2a_words[1], e2b_words[1];
        std::memcpy(e1a_words, e1a_buf, 8);
        std::memcpy(e1b_words, e1b_buf, 8);
        std::memcpy(e2a_words, e2a_buf, 4);
        std::memcpy(e2b_words, e2b_buf, 4);
        write_port_words(dut->in_hif4_e1_a, e1a_words, 2);
        write_port_words(dut->in_hif4_e1_b, e1b_words, 2);
        write_port_words(dut->in_hif4_e2_a, e2a_words, 1);
        write_port_words(dut->in_hif4_e2_b, e2b_words, 1);
    } else {
        clear_port(dut->in_hif4_e1_a);
        clear_port(dut->in_hif4_e1_b);
        clear_port(dut->in_hif4_e2_a);
        clear_port(dut->in_hif4_e2_b);
    }

    dut->in_c = raw_c;
    dut->in_a_datatype = dt;
    dut->in_b_datatype = dt;
    dut->in_c_datatype = static_cast<uint8_t>(spec.c_type);
    dut->in_scale_a_datatype = static_cast<uint8_t>(spec.scale_type);
    dut->in_scale_b_datatype = static_cast<uint8_t>(spec.scale_type);
    dut->in_last = is_last ? 1u : 0u;
}

struct CliArgs {
    std::string format;
    fs::path input_dir;
    fs::path output_file;
    fs::path stats_file;
    size_t max_cases = 0;  // 0 = all cases
    bool poison_inactive = false;
};

CliArgs parse_args(int argc, char** argv) {
    CliArgs args;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        auto need_val = [&](const std::string& flag) -> std::string {
            if (i + 1 >= argc) {
                std::cerr << "[ERROR] Missing value for " << flag << "\n";
                std::exit(2);
            }
            return argv[++i];
        };
        if (a == "--format") {
            args.format = need_val(a);
        } else if (a == "--input-dir") {
            args.input_dir = need_val(a);
        } else if (a == "--output-file") {
            args.output_file = need_val(a);
        } else if (a == "--stats-file") {
            args.stats_file = need_val(a);
        } else if (a == "--max-cases") {
            args.max_cases = static_cast<size_t>(std::stoull(need_val(a)));
        } else if (a == "--poison-inactive") {
            args.poison_inactive = true;
        } else {
            std::cerr << "[ERROR] Unknown argument: " << a << "\n";
            std::exit(2);
        }
    }
    if (args.format.empty() || args.input_dir.empty() || args.output_file.empty()) {
        std::cerr << "Usage: dp_top_eval --format <fmt> --input-dir <dir> --output-file <bin> "
                     "[--stats-file <json>] [--max-cases <N>] [--poison-inactive]\n";
        std::exit(2);
    }
    return args;
}

}  // namespace

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    const CliArgs args = parse_args(argc, argv);
    const dp_eval::FormatSpec spec = dp_eval::get_format_spec(args.format);

    // Load raw binary dataset files & auto-detect native group count (8 payload bytes per group)
    const auto c_init = read_bin_file<uint32_t>(args.input_dir / "c_init.bin");
    const size_t total_cases = c_init.size();
    const size_t n_cases = (args.max_cases > 0 && args.max_cases < total_cases)
                               ? args.max_cases
                               : total_cases;

    const auto a_data = read_bin_file<uint8_t>(args.input_dir / "a_data.bin");
    const auto b_data = read_bin_file<uint8_t>(args.input_dir / "b_data.bin");
    if (total_cases == 0 || (a_data.size() % (total_cases * 8)) != 0 || a_data.size() != b_data.size()) {
        std::cerr << "[ERROR] Invalid payload size for " << spec.name
                  << ": total_cases=" << total_cases
                  << " a_bytes=" << a_data.size() << " b_bytes=" << b_data.size() << "\n";
        return 2;
    }
    const size_t dataset_groups = a_data.size() / (total_cases * 8);
    if (dataset_groups < 1 || dataset_groups > static_cast<size_t>(TOTAL_GROUPS)) {
        std::cerr << "[ERROR] Dataset groups (" << dataset_groups
                  << ") out of range for compiled TOTAL_GROUPS=" << TOTAL_GROUPS << "\n";
        return 2;
    }
    const size_t payload_bytes = dataset_groups * 8;
    const size_t scale_bytes = expected_scale_bytes(spec, dataset_groups);

    std::vector<uint8_t> a_scale, b_scale;
    if (scale_bytes > 0) {
        a_scale = read_bin_file<uint8_t>(args.input_dir / "a_scale.bin");
        b_scale = read_bin_file<uint8_t>(args.input_dir / "b_scale.bin");
        if (a_scale.size() != total_cases * scale_bytes ||
            b_scale.size() != total_cases * scale_bytes) {
            std::cerr << "[ERROR] Scale size mismatch for " << spec.name
                      << ": expected " << (total_cases * scale_bytes)
                      << " bytes, got a=" << a_scale.size() << " b=" << b_scale.size() << "\n";
            return 2;
        }
    }

    std::vector<uint8_t> a_e1, b_e1, a_e2, b_e2;
    size_t e1_bytes = 0;
    size_t e2_bytes = 0;
    if (spec.has_hif4_meta) {
        if (dataset_groups > static_cast<size_t>(HIF4_GROUPS)) {
            std::cerr << "[ERROR] HiF4 dataset groups (" << dataset_groups
                      << ") exceed compiled HIF4_GROUPS=" << HIF4_GROUPS << "\n";
            return 2;
        }
        e1_bytes = (dataset_groups * 4 + 7) / 8;
        e2_bytes = (dataset_groups * 2 + 7) / 8;
        a_e1 = read_bin_file<uint8_t>(args.input_dir / "a_e1.bin");
        b_e1 = read_bin_file<uint8_t>(args.input_dir / "b_e1.bin");
        a_e2 = read_bin_file<uint8_t>(args.input_dir / "a_e2.bin");
        b_e2 = read_bin_file<uint8_t>(args.input_dir / "b_e2.bin");
        if (a_e1.size() != total_cases * e1_bytes || b_e1.size() != total_cases * e1_bytes ||
            a_e2.size() != total_cases * e2_bytes || b_e2.size() != total_cases * e2_bytes) {
            std::cerr << "[ERROR] HiF4 metadata size mismatch (expected e1=" << e1_bytes
                      << "B e2=" << e2_bytes << "B per case)\n";
            return 2;
        }
    }

    // Instantiate Vdp_top
    auto contextp = std::make_unique<VerilatedContext>();
    auto dut = std::make_unique<Vdp_top>(contextp.get());

    // Initialize inputs & assert synchronous active-low reset for 2 cycles
    dut->clock = 0;
    dut->rst_n = 0;
    drive_idle(dut.get());
    dut->in_a_datatype = 0;
    dut->in_b_datatype = 0;
    dut->in_c_datatype = 0;
    clear_port(dut->in_scale_a);
    clear_port(dut->in_scale_b);
    dut->in_scale_a_datatype = 0;
    dut->in_scale_b_datatype = 0;
    clear_port(dut->in_hif4_e1_a);
    clear_port(dut->in_hif4_e1_b);
    clear_port(dut->in_hif4_e2_a);
    clear_port(dut->in_hif4_e2_b);
    dut->in_c = 0;
    clear_port(dut->in_a);
    clear_port(dut->in_b);

    for (int r = 0; r < 2; ++r) {
        dut->clock = 0;
        dut->eval();
        dut->clock = 1;
        dut->eval();
    }

    // Release reset and stream all n_cases at II=1 + DP_LATENCY drain cycles
    dut->rst_n = 1;
    std::vector<uint32_t> outputs(n_cases, 0u);
    int64_t pending[DP_LATENCY];
    uint8_t pending_last[DP_LATENCY];
    for (int i = 0; i < DP_LATENCY; ++i) {
        pending[i] = -1;
        pending_last[i] = 0;
    }

    const auto t_start = std::chrono::steady_clock::now();

    size_t accepted = 0;
    size_t received = 0;
    const size_t total_cycles = n_cases + static_cast<size_t>(DP_LATENCY);

    for (size_t cyc = 0; cyc < total_cycles; ++cyc) {
        dut->clock = 0;

        const bool drive_valid = (cyc < n_cases);
        const bool is_last = drive_valid && (cyc == n_cases - 1);
        if (drive_valid) {
            const uint8_t* raw_sa = scale_bytes ? &a_scale[cyc * scale_bytes] : nullptr;
            const uint8_t* raw_sb = scale_bytes ? &b_scale[cyc * scale_bytes] : nullptr;
            const uint8_t* raw_e1a = spec.has_hif4_meta ? &a_e1[cyc * e1_bytes] : nullptr;
            const uint8_t* raw_e1b = spec.has_hif4_meta ? &b_e1[cyc * e1_bytes] : nullptr;
            const uint8_t* raw_e2a = spec.has_hif4_meta ? &a_e2[cyc * e2_bytes] : nullptr;
            const uint8_t* raw_e2b = spec.has_hif4_meta ? &b_e2[cyc * e2_bytes] : nullptr;

            drive_case(
                dut.get(),
                spec,
                dataset_groups,
                args.poison_inactive,
                &a_data[cyc * payload_bytes],
                &b_data[cyc * payload_bytes],
                c_init[cyc],
                raw_sa,
                raw_sb,
                raw_e1a,
                raw_e1b,
                e1_bytes,
                raw_e2a,
                raw_e2b,
                e2_bytes,
                is_last
            );
        } else {
            drive_idle(dut.get());
        }

        // Evaluate combinational logic & pre-edge registered outputs
        dut->eval();

        // Check atomic ready handshake
        const uint8_t exp_ready = drive_valid ? 1u : 0u;
        if (dut->out_a_ready != exp_ready ||
            dut->out_b_ready != exp_ready ||
            dut->out_c_ready != exp_ready) {
            std::cerr << "[FAIL] Atomic ready mismatch at cycle " << cyc
                      << " (expected=" << int(exp_ready)
                      << " got={" << int(dut->out_a_ready) << ","
                      << int(dut->out_b_ready) << "," << int(dut->out_c_ready) << "})\n";
            return 1;
        }

        // Check fixed-latency L=8 output valid, datatype, and last
        const int64_t out_idx = pending[DP_LATENCY - 1];
        const uint8_t exp_valid = (out_idx >= 0) ? 1u : 0u;
        if (dut->out_valid != exp_valid) {
            std::cerr << "[FAIL] out_valid mismatch at cycle " << cyc
                      << " (expected=" << int(exp_valid)
                      << " got=" << int(dut->out_valid) << ")\n";
            return 1;
        }
        if (exp_valid) {
            const uint8_t exp_c_type = static_cast<uint8_t>(spec.c_type);
            if (dut->out_d_datatype != exp_c_type) {
                std::cerr << "[FAIL] out_d_datatype mismatch at case " << out_idx
                          << " (expected=" << int(exp_c_type)
                          << " got=" << int(dut->out_d_datatype) << ")\n";
                return 1;
            }
            if (dut->out_last != pending_last[DP_LATENCY - 1]) {
                std::cerr << "[FAIL] out_last mismatch at case " << out_idx
                          << " (expected=" << int(pending_last[DP_LATENCY - 1])
                          << " got=" << int(dut->out_last) << ")\n";
                return 1;
            }
            outputs[static_cast<size_t>(out_idx)] = dut->out_d;
            ++received;
        }

        // Advance pipeline tracker
        for (int s = DP_LATENCY - 1; s > 0; --s) {
            pending[s] = pending[s - 1];
            pending_last[s] = pending_last[s - 1];
        }
        if (drive_valid) {
            pending[0] = static_cast<int64_t>(cyc);
            pending_last[0] = is_last ? 1u : 0u;
            ++accepted;
        } else {
            pending[0] = -1;
            pending_last[0] = 0u;
        }

        // Rising edge: latch pipeline registers
        dut->clock = 1;
        dut->eval();
    }

    const auto t_end = std::chrono::steady_clock::now();
    const double elapsed_sec = std::chrono::duration<double>(t_end - t_start).count();

    if (accepted != n_cases || received != n_cases) {
        std::cerr << "[FAIL] Pipeline count mismatch: accepted=" << accepted
                  << " received=" << received << " expected=" << n_cases << "\n";
        return 1;
    }

    write_bin_file(args.output_file, outputs);

    const double cases_per_sec = elapsed_sec > 0.0 ? (static_cast<double>(n_cases) / elapsed_sec) : 0.0;
    if (!args.stats_file.empty()) {
        fs::create_directories(args.stats_file.parent_path());
        std::ofstream ofs(args.stats_file);
        ofs << "{\n"
            << "  \"format\": \"" << spec.name << "\",\n"
            << "  \"dataset_groups\": " << dataset_groups << ",\n"
            << "  \"total_groups\": " << TOTAL_GROUPS << ",\n"
            << "  \"poison_inactive\": " << (args.poison_inactive ? "true" : "false") << ",\n"
            << "  \"n_cases\": " << n_cases << ",\n"
            << "  \"total_dataset_cases\": " << total_cases << ",\n"
            << "  \"cycles\": " << total_cycles << ",\n"
            << "  \"accepted\": " << accepted << ",\n"
            << "  \"received\": " << received << ",\n"
            << "  \"latency\": " << DP_LATENCY << ",\n"
            << "  \"ii\": 1,\n"
            << "  \"protocol_pass\": true,\n"
            << "  \"elapsed_sec\": " << elapsed_sec << ",\n"
            << "  \"cases_per_sec\": " << cases_per_sec << "\n"
            << "}\n";
    }

    std::printf("PASS format=%s G=%zu/%d poison=%d cases=%zu/%zu cycles=%zu elapsed=%.3fs speed=%.0f cases/s\n",
                spec.name.c_str(), dataset_groups, TOTAL_GROUPS, args.poison_inactive ? 1 : 0,
                n_cases, total_cases, total_cycles, elapsed_sec, cases_per_sec);
    return 0;
}
