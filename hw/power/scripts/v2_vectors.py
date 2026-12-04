#!/usr/bin/env python3
"""v2.0 binary workload -> GLS/RTL vector exporter for unified dp_top & ratio wrappers.

Consumes `test/testdata_arch/data/dataset_power_multik_v1/<fmt>/K<native_K>/` directly
(first 1,024 Qwen3-8B slices) plus the Verilator-verified `dut_out.bin`, matching the
exact bit-packing of `test/dp_top_eval/sim/dp_top_eval_main.cpp`:
  - Inactive extension group ports are held strictly at 0 (no 0xFF poison) for clean power gating.
  - Prepends a legal all-mode zero-data + unit-scale initialization sequence (16 cycles per
    supported gating bucket) so all non-reset precision-gated DFFEs flush cleanly from X to 0
    before the 1,024 workload cycles begin (zero `force` statements).
"""
from pathlib import Path
import hashlib
import struct
import sys
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "test") not in sys.path:
    sys.path.insert(0, str(ROOT / "test"))

from dp_top_eval.registry import (  # noqa: E402
    SUPPORTED_FORMATS,
    load_dataset_manifest,
    profile_native_groups,
    profile_native_k,
    profile_supported_formats,
)

SCALE_CODE = {"NONE": 0, "E8M0": 1, "E4M3": 2, "E6M2": 3}
UNIT_SCALE_BYTE = {"NONE": 0x00, "E8M0": 0x7F, "E4M3": 0x38, "E6M2": 0xC0}
WORKLOAD_CASES = 1024
INIT_CYCLES_PER_MODE = 16


def groups_per_scale_block(fmt: str) -> int:
    # The registry specifies scale bytes for four base groups.
    scale_bytes = SUPPORTED_FORMATS[fmt].scale_bytes
    return 4 // scale_bytes if scale_bytes else 0


def init_modes_for_profile(num_base: int, num_qe: int, num_q: int, num_e: int, enable_int8: int = 1) -> List[str]:
    """Minimal legal mode list whose 16-cycle zero-flushes activate every precision-gated DFFE bucket."""
    supported = set(profile_supported_formats(num_base, num_qe, num_q, num_e, enable_int8))
    # One representative per gating bucket:
    # - Base: tf32 (hi6), fp16 (hi6+atom1), bf16 (mid), mxfp8_e4m3 (q23+special), mxfp4/nvfp4/hif4 (e_payload+scale_coeff), int8 (c_int)
    # - QE:   mxfp8_e4m3, mxfp4_e2m1, nvfp4_e2m1, hif4
    # - Q:    mxfp8_e4m3
    # - E:    mxfp4_e2m1, nvfp4_e2m1, hif4
    ordered_reps = [
        "tf32", "fp16", "bf16", "mxfp8_e4m3", "mxfp4_e2m1", "nvfp4_e2m1", "hif4", "int8"
    ]
    return [m for m in ordered_reps if m in supported]


def port_geometry(top: str, ratio: Dict[str, int]) -> Dict[str, int]:
    """Exact physical port widths of `top` (thin wrapper or raw parameterized dp_top)."""
    total_groups = ratio["num_base_groups"] + ratio["num_qe_groups"] + ratio["num_q_groups"] + ratio["num_e_groups"]
    hif4_groups = ratio["num_base_groups"] + ratio["num_qe_groups"] + ratio["num_e_groups"]
    if top != "dp_top" and hif4_groups == 0:
        return {"groups": total_groups, "has_hif4": 0, "hif4_e1_w": 1, "hif4_e2_w": 1}
    if top == "dp_top":
        return {
            "groups": total_groups,
            "has_hif4": 1,
            "hif4_e1_w": max(1, hif4_groups * 4),
            "hif4_e2_w": max(1, hif4_groups * 2),
        }
    # All other thin wrappers (dp_top_e64, dp_top_q32e64, dp_top_t8h16*) expose GROUPS*4 / GROUPS*2 HiF4 ports
    return {
        "groups": total_groups,
        "has_hif4": 1,
        "hif4_e1_w": total_groups * 4,
        "hif4_e2_w": total_groups * 2,
    }


def _pack_u64_groups_hex(raw_bytes: bytes, active_groups: int, total_groups: int, fmt: str) -> str:
    """Pack active_groups * 8B little-endian into total_groups * 64-bit big-endian hex word."""
    info = SUPPORTED_FORMATS[fmt]
    mask_fp6 = fmt in ("mxfp6_e3m2", "mxfp6_e2m3")
    is_tf32 = fmt == "tf32"
    val = 0
    for g in range(active_groups):
        chunk = bytearray(raw_bytes[g * 8 : (g + 1) * 8])
        if mask_fp6:
            for i in range(8):
                chunk[i] &= 0xFC
        w0, w1 = struct.unpack("<II", chunk)
        if is_tf32:
            w0 &= 0xFFFFE000
            w1 &= 0xFFFFE000
        g_val = w0 | (w1 << 32)
        val |= g_val << (g * 64)
    hex_digits = total_groups * 16
    return f"{val:0{hex_digits}x}"


def _pack_scale_hex(raw_scales: bytes, active_groups: int, total_groups: int, fmt: str) -> str:
    """Broadcast block scales across active_groups (inactive groups stay 0) into total_groups*8b hex."""
    gpb = groups_per_scale_block(fmt)
    val = 0
    if gpb > 0:
        for g in range(active_groups):
            sb = raw_scales[g // gpb]
            val |= int(sb) << (g * 8)
    return f"{val:0{total_groups * 2}x}"


def _pack_bits_hex(raw_bytes: bytes, bit_width: int) -> str:
    val = int.from_bytes(raw_bytes, "little") & ((1 << bit_width) - 1)
    hex_digits = (bit_width + 3) // 4
    return f"{val:0{hex_digits}x}"


def _unit_scale_hex(fmt: str, total_groups: int) -> str:
    st = SUPPORTED_FORMATS[fmt].scale_type
    sb = UNIT_SCALE_BYTE[st]
    val = 0
    for g in range(total_groups):
        val |= sb << (g * 8)
    return f"{val:0{total_groups * 2}x}"


def export_power_vectors(
    *,
    dataset_dir: Path,
    verify_run_dir: Path,
    work_dir: Path,
    top: str,
    ratio: Dict[str, int],
    fmt: str,
    workload_cases: int = WORKLOAD_CASES,
) -> dict:
    """Generate the two simulator inputs and return the vector receipt."""
    work_dir.mkdir(parents=True, exist_ok=True)
    nb = ratio["num_base_groups"]
    nqe = ratio["num_qe_groups"]
    nq = ratio["num_q_groups"]
    ne = ratio["num_e_groups"]
    enable_int8 = ratio.get("enable_int8", 1 if nb > 0 else 0)

    geom = port_geometry(top, ratio)
    total_groups = geom["groups"]
    e1_w = geom["hif4_e1_w"]
    e2_w = geom["hif4_e2_w"]
    zero_ab = "0" * (total_groups * 16)
    zero_e1 = "0" * ((e1_w + 3) // 4)
    zero_e2 = "0" * ((e2_w + 3) // 4)

    # Locate native-K dataset directory
    manifest = load_dataset_manifest(dataset_dir)
    if manifest is None or "datasets" not in manifest:
        raise FileNotFoundError(f"Expected dataset_power_multik_v1 manifest in {dataset_dir}")
    if manifest.get("power_slice") != {"start": 0, "count": workload_cases, "category": "real_qwen3_8b"}:
        raise ValueError("Dataset manifest does not identify the first 1,024 rows as Qwen3-8B power inputs")
    native_k = profile_native_k(fmt, nb, nqe, nq, ne)
    active_groups = profile_native_groups(fmt, nb, nqe, nq, ne)
    ds_key = f"{fmt}_K{native_k}"
    if ds_key not in manifest["datasets"]:
        raise KeyError(f"Dataset '{ds_key}' not found in {dataset_dir}")
    ds_meta = manifest["datasets"][ds_key]
    if (ds_meta["format"], ds_meta["k"], ds_meta["groups"], ds_meta["power_cases"]) != (
        fmt, native_k, active_groups, workload_cases
    ):
        raise ValueError(f"Dataset manifest geometry differs for {ds_key}")
    in_dir = (dataset_dir / ds_meta["subdir"]).resolve()
    if not in_dir.is_relative_to(dataset_dir.resolve()):
        raise ValueError(f"Dataset path escapes its root: {ds_key}")

    # Read verified Verilator reference dut_out.bin[0..workload_cases-1]
    ref_path = verify_run_dir / "outputs" / fmt / "dut_out.bin"
    if not ref_path.is_file():
        raise FileNotFoundError(f"Missing Verilator reference output: {ref_path}")
    ref_bytes = ref_path.read_bytes()
    if len(ref_bytes) < workload_cases * 4:
        raise ValueError(f"Reference {ref_path} has fewer than {workload_cases} outputs")
    ref_words = struct.unpack(f"<{workload_cases}I", ref_bytes[: workload_cases * 4])

    # Load binary inputs (first workload_cases = Qwen3-8B real GEMM slices)
    payload_bytes = active_groups * 8
    a_raw = (in_dir / "a_data.bin").read_bytes()
    b_raw = (in_dir / "b_data.bin").read_bytes()
    c_raw = (in_dir / "c_init.bin").read_bytes()
    info = SUPPORTED_FORMATS[fmt]
    gpb = groups_per_scale_block(fmt)
    scale_bytes = (active_groups + gpb - 1) // gpb if gpb > 0 else 0
    sa_raw = (in_dir / "a_scale.bin").read_bytes() if scale_bytes > 0 else b""
    sb_raw = (in_dir / "b_scale.bin").read_bytes() if scale_bytes > 0 else b""

    has_hif4_meta = info.has_hif4_meta
    e1_bytes = (active_groups * 4 + 7) // 8 if has_hif4_meta else 0
    e2_bytes = (active_groups * 2 + 7) // 8 if has_hif4_meta else 0
    e1a_raw = (in_dir / "a_e1.bin").read_bytes() if has_hif4_meta else b""
    e1b_raw = (in_dir / "b_e1.bin").read_bytes() if has_hif4_meta else b""
    e2a_raw = (in_dir / "a_e2.bin").read_bytes() if has_hif4_meta else b""
    e2b_raw = (in_dir / "b_e2.bin").read_bytes() if has_hif4_meta else b""
    input_digest = hashlib.sha256()
    for data, width in ((a_raw, payload_bytes), (b_raw, payload_bytes), (c_raw, 4),
                        (sa_raw, scale_bytes), (sb_raw, scale_bytes), (e1a_raw, e1_bytes),
                        (e1b_raw, e1_bytes), (e2a_raw, e2_bytes), (e2b_raw, e2_bytes)):
        if len(data) < workload_cases * width:
            raise ValueError(f"Truncated {fmt} workload in {in_dir}")
        input_digest.update(data[:workload_cases * width])
    c_words = struct.unpack(f"<{workload_cases}I", c_raw[:workload_cases * 4])

    # 1. Legal all-mode zero-flush initialization (clears all non-reset precision-gated DFFEs from X to 0)
    init_modes = init_modes_for_profile(nb, nqe, nq, ne, enable_int8)
    init_rows: List[str] = []
    for mode in init_modes:
        mi = SUPPORTED_FORMATS[mode]
        sc_code = SCALE_CODE[mi.scale_type]
        c_dt = 1 if mi.c_dtype == "int32" else 0
        sc_hex = _unit_scale_hex(mode, total_groups)
        for _ in range(INIT_CYCLES_PER_MODE):
            init_rows.append(
                f"{mi.dt_code} {c_dt} {sc_code} 0 {zero_ab} {zero_ab} 00000000 "
                f"{sc_hex} {sc_hex} {zero_e1} {zero_e2} {zero_e1} {zero_e2}"
            )
    init_count = len(init_rows)

    # 2. 1,024 Qwen3-8B workload vectors (inactive extension groups held strictly at 0)
    sc_code_w = SCALE_CODE[info.scale_type]
    c_dt_w = 1 if info.c_dtype == "int32" else 0
    workload_rows: List[str] = []
    for idx in range(workload_cases):
        a_hex = _pack_u64_groups_hex(a_raw[idx * payload_bytes : (idx + 1) * payload_bytes], active_groups, total_groups, fmt)
        b_hex = _pack_u64_groups_hex(b_raw[idx * payload_bytes : (idx + 1) * payload_bytes], active_groups, total_groups, fmt)
        c_hex = f"{c_words[idx]:08x}"
        sa_hex = _pack_scale_hex(sa_raw[idx * scale_bytes : (idx + 1) * scale_bytes], active_groups, total_groups, fmt) if scale_bytes else ("0" * (total_groups * 2))
        sb_hex = _pack_scale_hex(sb_raw[idx * scale_bytes : (idx + 1) * scale_bytes], active_groups, total_groups, fmt) if scale_bytes else ("0" * (total_groups * 2))
        if has_hif4_meta:
            e1a_hex = _pack_bits_hex(e1a_raw[idx * e1_bytes : (idx + 1) * e1_bytes], e1_w)
            e1b_hex = _pack_bits_hex(e1b_raw[idx * e1_bytes : (idx + 1) * e1_bytes], e1_w)
            e2a_hex = _pack_bits_hex(e2a_raw[idx * e2_bytes : (idx + 1) * e2_bytes], e2_w)
            e2b_hex = _pack_bits_hex(e2b_raw[idx * e2_bytes : (idx + 1) * e2_bytes], e2_w)
        else:
            e1a_hex, e1b_hex, e2a_hex, e2b_hex = zero_e1, zero_e1, zero_e2, zero_e2
        last_flag = 1 if idx == workload_cases - 1 else 0
        workload_rows.append(
            f"{info.dt_code} {c_dt_w} {sc_code_w} {last_flag} {a_hex} {b_hex} {c_hex} "
            f"{sa_hex} {sb_hex} {e1a_hex} {e2a_hex} {e1b_hex} {e2b_hex}"
        )

    total_count = init_count + workload_cases
    (work_dir / "vectors.txt").write_text(
        f"{total_count} {init_count}\n" + "\n".join(init_rows + workload_rows) + "\n",
        encoding="utf-8",
    )
    (work_dir / "workload_expected.txt").write_text(
        "\n".join(f"{w:08x}" for w in ref_words) + "\n",
        encoding="utf-8",
    )
    meta = {
        "format": fmt,
        "dataset_key": ds_key,
        "dataset_version": manifest["version"],
        "dataset_seed": manifest["seed"],
        "dataset_dir": str(in_dir),
        "native_k": native_k,
        "active_groups": active_groups,
        "total_groups": total_groups,
        "init_modes": init_modes,
        "init_cycles_per_mode": INIT_CYCLES_PER_MODE,
        "init_count": init_count,
        "workload_cases": workload_cases,
        "total_count": total_count,
        "inactive_port_policy": "static_zero_for_power_gating",
        "init_policy": "legal_all_mode_zero_data_unit_scale_no_force",
        "port_geometry": geom,
        "workload_input_sha256": input_digest.hexdigest(),
        "workload_reference_sha256": hashlib.sha256(ref_bytes[:workload_cases * 4]).hexdigest(),
    }
    return meta


def render_power_tb(
    *,
    template_path: Path,
    top: str,
    ratio: Dict[str, int],
    period_ns: float,
    dut_parameters: Dict[str, int] = None,
) -> Tuple[str, Dict[str, int]]:
    """Render dp_power_tb.sv.in for any DP profile, port geometry, and target clock period."""
    geom = port_geometry(top, ratio)
    half_period_fs = int(round(period_ns * 1e6 / 2.0))
    period_fs = 2 * half_period_fs
    window_duration_fs = 512 * period_fs
    if geom["has_hif4"]:
        hif4_conn = (
            "    .in_hif4_e1_a        (in_hif4_e1_a),\n"
            "    .in_hif4_e1_b        (in_hif4_e1_b),\n"
            "    .in_hif4_e2_a        (in_hif4_e2_a),\n"
            "    .in_hif4_e2_b        (in_hif4_e2_b),"
        )
    else:
        hif4_conn = "    // No HiF4 ports on this dedicated Q wrapper"

    if dut_parameters:
        param_items = ", ".join(f".{k}({v})" for k, v in sorted(dut_parameters.items()))
        param_block = f"#({param_items})"
    else:
        param_block = ""

    text = template_path.read_text(encoding="utf-8")
    replacements = {
        "@TOP@": top,
        "@GROUPS@": str(geom["groups"]),
        "@HIF4_E1_W@": str(geom["hif4_e1_w"]),
        "@HIF4_E2_W@": str(geom["hif4_e2_w"]),
        "@HAS_HIF4@": str(geom["has_hif4"]),
        "@HALF_PERIOD_FS@": str(half_period_fs),
        "@DUT_PARAM_BLOCK@": param_block,
        "@HIF4_PORT_CONNECTIONS@": hif4_conn,
    }
    for old, new in replacements.items():
        text = text.replace(old, new)

    timing_info = {
        "half_period_fs": half_period_fs,
        "period_fs": period_fs,
        "window_duration_fs": window_duration_fs,
        "frequency_hz": 1e15 / period_fs,
    }
    return text, timing_info
