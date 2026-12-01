// High-throughput Verilator C++ harness for dp_top binary-dataset accuracy testing.
// Directly loads raw .bin files, converts raw formats/scales to the dp_top interface,
// drives Vdp_top at II=1 with full L=8 protocol checks, and dumps raw binary outputs
// (rtl_out_fp32.bin or rtl_out_int32.bin) without aborting on numerical differences.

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
#include <vector>

namespace fs = std::filesystem;

namespace {

constexpr int DP_LATENCY = 8;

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

void drive_idle(Vdp_top* dut) {
    dut->in_a_valid = 0;
    dut->in_b_valid = 0;
    dut->in_c_valid = 0;
    dut->in_last = 0;
}

void drive_packet(Vdp_top* dut, const dp_eval::DpTopInput& pkt) {
    dut->in_a_valid = 1;
    dut->in_b_valid = 1;
    dut->in_c_valid = 1;
    for (int w = 0; w < 8; ++w) {
        dut->in_a[w] = pkt.in_a[w];
        dut->in_b[w] = pkt.in_b[w];
    }
    dut->in_c = pkt.in_c;
    dut->in_a_datatype = pkt.in_a_datatype;
    dut->in_b_datatype = pkt.in_b_datatype;
    dut->in_c_datatype = pkt.in_c_datatype;
    dut->in_scale_a = pkt.in_scale_a;
    dut->in_scale_b = pkt.in_scale_b;
    dut->in_scale_a_datatype = pkt.in_scale_a_datatype;
    dut->in_scale_b_datatype = pkt.in_scale_b_datatype;
    dut->in_hif4_e1_a = pkt.in_hif4_e1_a;
    dut->in_hif4_e1_b = pkt.in_hif4_e1_b;
    dut->in_hif4_e2_a = pkt.in_hif4_e2_a;
    dut->in_hif4_e2_b = pkt.in_hif4_e2_b;
    dut->in_last = pkt.in_last;
}

struct CliArgs {
    std::string format;
    fs::path input_dir;
    fs::path output_file;
    fs::path stats_file;
    size_t max_cases = 0;  // 0 = all cases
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
        } else {
            std::cerr << "[ERROR] Unknown argument: " << a << "\n";
            std::exit(2);
        }
    }
    if (args.format.empty() || args.input_dir.empty() || args.output_file.empty()) {
        std::cerr << "Usage: dp_top_eval --format <fmt> --input-dir <dir> --output-file <bin> "
                     "[--stats-file <json>] [--max-cases <N>]\n";
        std::exit(2);
    }
    return args;
}

}  // namespace

int main(int argc, char** argv) {
    Verilated::commandArgs(argc, argv);
    const CliArgs args = parse_args(argc, argv);
    const dp_eval::FormatSpec spec = dp_eval::get_format_spec(args.format);

    // Load raw binary dataset files
    const auto c_init = read_bin_file<uint32_t>(args.input_dir / "c_init.bin");
    const size_t total_cases = c_init.size();
    const size_t n_cases = (args.max_cases > 0 && args.max_cases < total_cases)
                               ? args.max_cases
                               : total_cases;

    const auto a_data = read_bin_file<uint8_t>(args.input_dir / "a_data.bin");
    const auto b_data = read_bin_file<uint8_t>(args.input_dir / "b_data.bin");
    if (a_data.size() != total_cases * spec.payload_bytes ||
        b_data.size() != total_cases * spec.payload_bytes) {
        std::cerr << "[ERROR] Payload size mismatch for " << spec.name
                  << ": expected " << (total_cases * spec.payload_bytes)
                  << " bytes, got a=" << a_data.size() << " b=" << b_data.size() << "\n";
        return 2;
    }

    std::vector<uint8_t> a_scale, b_scale;
    if (spec.scale_bytes > 0) {
        a_scale = read_bin_file<uint8_t>(args.input_dir / "a_scale.bin");
        b_scale = read_bin_file<uint8_t>(args.input_dir / "b_scale.bin");
        if (a_scale.size() != total_cases * spec.scale_bytes ||
            b_scale.size() != total_cases * spec.scale_bytes) {
            std::cerr << "[ERROR] Scale size mismatch for " << spec.name
                      << ": expected " << (total_cases * spec.scale_bytes)
                      << " bytes, got a=" << a_scale.size() << " b=" << b_scale.size() << "\n";
            return 2;
        }
    }

    std::vector<uint16_t> a_e1, b_e1;
    std::vector<uint8_t> a_e2, b_e2;
    if (spec.has_hif4_meta) {
        a_e1 = read_bin_file<uint16_t>(args.input_dir / "a_e1.bin");
        b_e1 = read_bin_file<uint16_t>(args.input_dir / "b_e1.bin");
        a_e2 = read_bin_file<uint8_t>(args.input_dir / "a_e2.bin");
        b_e2 = read_bin_file<uint8_t>(args.input_dir / "b_e2.bin");
        if (a_e1.size() != total_cases || b_e1.size() != total_cases ||
            a_e2.size() != total_cases || b_e2.size() != total_cases) {
            std::cerr << "[ERROR] HiF4 metadata size mismatch\n";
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
    dut->in_scale_a = 0;
    dut->in_scale_b = 0;
    dut->in_scale_a_datatype = 0;
    dut->in_scale_b_datatype = 0;
    dut->in_hif4_e1_a = 0;
    dut->in_hif4_e1_b = 0;
    dut->in_hif4_e2_a = 0;
    dut->in_hif4_e2_b = 0;
    dut->in_c = 0;
    for (int w = 0; w < 8; ++w) {
        dut->in_a[w] = 0;
        dut->in_b[w] = 0;
    }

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
            const uint8_t* raw_sa = spec.scale_bytes ? &a_scale[cyc * spec.scale_bytes] : nullptr;
            const uint8_t* raw_sb = spec.scale_bytes ? &b_scale[cyc * spec.scale_bytes] : nullptr;
            const uint16_t e1a = spec.has_hif4_meta ? a_e1[cyc] : 0u;
            const uint16_t e1b = spec.has_hif4_meta ? b_e1[cyc] : 0u;
            const uint8_t e2a = spec.has_hif4_meta ? a_e2[cyc] : 0u;
            const uint8_t e2b = spec.has_hif4_meta ? b_e2[cyc] : 0u;

            const auto pkt = dp_eval::pack_case(
                spec,
                &a_data[cyc * spec.payload_bytes],
                &b_data[cyc * spec.payload_bytes],
                c_init[cyc],
                raw_sa,
                raw_sb,
                e1a,
                e1b,
                e2a,
                e2b,
                is_last
            );
            drive_packet(dut.get(), pkt);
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

    std::printf("PASS format=%s cases=%zu/%zu cycles=%zu elapsed=%.3fs speed=%.0f cases/s\n",
                spec.name.c_str(), n_cases, total_cases, total_cycles, elapsed_sec, cases_per_sec);
    return 0;
}
