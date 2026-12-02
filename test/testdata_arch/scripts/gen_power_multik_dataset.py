#!/usr/bin/env python3
"""
Generate unified Power + Multi-K Lite binary datasets under:
  test/testdata_arch/data/dataset_power_multik_v1/

Design goals:
  1. Unified Power Workload (cases 0..1023, category=5 'real_qwen3_8b'):
     Every format and every parallelism K slices A[:, :K], B[:, :K], C_fp32 from the
     EXACT SAME 1,024-sample K=256 Qwen3-8B BF16 GEMM pool, quantized with the single
     canonical v2.0 quantizer/scale convention in formats.py. This guarantees strictly
     apples-to-apples switching activity and power comparisons across all DP ratios.
  2. Lightweight Native-K Structural Stress (cases 1024..2047):
     Targeted 1,024-case native-K suite exercising:
       - Single-group isolation sweep across every group g = 0..G-1 (wiring & HIF4_SLOT)
       - Full-G simultaneous mixed-sign accumulation (8/10/14/18-input CSA & cin_sum)
       - Cross-group cancellation & upper-group scale/exponent E_max dominance
       - Upper-group zeros (-0.0 AND-reduction), infinities, NaNs (including scale NaN), subnormals

Coverage (35 datasets x 2,048 cases):
  - Fixed-K base formats: tf32 (K=8), fp16 (K=16), bf16 (K=16), int8 (K=32)
  - Q formats (mxfp8_e4m3, mxfp8_e5m2, mxfp6_e3m2, mxfp6_e2m3): K in {32, 64, 96, 128}
  - E formats (mxfp4_e2m1, nvfp4_e2m1, hif4):                   K in {64, 96, 128, 192, 256}
"""

import json
from pathlib import Path
import numpy as np

from formats import (
    CATEGORIES,
    CAT_TO_ID,
    FORMAT_REGISTRY,
    LUT_E6M2,
    POS_E2M1_C,
    POS_E2M1_V,
    POS_E2M3_C,
    POS_E2M3_V,
    POS_E3M2_C,
    POS_E3M2_V,
    POS_E4M3_C,
    POS_E4M3_V,
    POS_E5M2_C,
    POS_E5M2_V,
    POS_E6M2_C,
    POS_E6M2_V,
    bf16_u16_to_f32,
    f32_to_bf16_u16,
    f32_to_fp16_u16,
    f32_to_tf32_u32,
    pack_u4x2,
    quantize_int8,
    quantize_mx_block,
    quantize_nvfp4_block,
    quantize_pos_rne,
)

BASE_DIR = Path("/home/songxy/workspace/DP-Puzzel/test/testdata_arch")
QWEN_K256_POOL = BASE_DIR / "data/qwen3_8b_raw/qwen3_8b_bf16_k256_pool.npz"
OUT_ROOT = BASE_DIR / "data/dataset_power_multik_v1"

SEED = 20261202
POWER_CASES = 1024
STRESS_CASES = 1024
TOTAL_CASES = POWER_CASES + STRESS_CASES

DATASET_SPECS = [
    # Fixed-K base formats (4 groups)
    ("tf32", [8]),
    ("fp16", [16]),
    ("bf16", [16]),
    ("int8", [32]),
    # Q formats (4, 8, 12, 16 groups -> K = 32, 64, 96, 128)
    ("mxfp8_e4m3", [32, 64, 96, 128]),
    ("mxfp8_e5m2", [32, 64, 96, 128]),
    ("mxfp6_e3m2", [32, 64, 96, 128]),
    ("mxfp6_e2m3", [32, 64, 96, 128]),
    # E formats (4, 6, 8, 12, 16 groups -> K = 64, 96, 128, 192, 256)
    ("mxfp4_e2m1", [64, 96, 128, 192, 256]),
    ("nvfp4_e2m1", [64, 96, 128, 192, 256]),
    ("hif4",       [64, 96, 128, 192, 256]),
]


def groups_for_format_k(fmt: str, k: int) -> int:
    epg = {"T": 2, "H": 4, "Q": 8, "E": 16, "I": 8}[FORMAT_REGISTRY[fmt]["family"]]
    assert k % epg == 0, f"{fmt} K={k} not divisible by elems_per_group={epg}"
    return k // epg


def quantize_hif4_arbitrary_k(x_f32: np.ndarray):
    """
    HiF4 quantization for arbitrary K = 16 * G (G in {4, 6, 8, 12, 16}).
    Every 64 elements (4 groups) share 1 E6M2 scale; partial tail block (e.g., 32 elems for K=96)
    gets its own E6M2 scale byte.
    Returns:
      data_u4x2:  [N, K // 2] uint8
      scale_e6m2: [N, ceil(K / 64)] uint8
      e1_bytes:   [N, K // 32] uint8        (bit j = e1 for 4-elem subblock j)
      e2_bytes:   [N, ceil(K / 64)] uint8   (bit j = e2 for 8-elem subblock j)
    Note: for K=64, layouts are 100% byte-identical to dataset_v1 (32B, 1B, 2B LE u16, 1B u8).
    """
    N, K = x_f32.shape
    assert K % 16 == 0
    x64 = x_f32.astype(np.float64)
    nb = (K + 63) // 64

    nibbles = np.empty((N, K), dtype=np.uint8)
    scale_c = np.empty((N, nb), dtype=np.uint8)
    e1_bits = np.zeros((N, K // 4), dtype=np.uint8)
    e2_bits = np.zeros((N, K // 8), dtype=np.uint8)

    for b in range(nb):
        lo = b * 64
        hi = min(lo + 64, K)
        blk_len = hi - lo
        xb = x64[:, lo:hi]
        g_max = np.max(np.abs(xb), axis=-1)
        sc = quantize_pos_rne(g_max / 7.0, POS_E6M2_V, POS_E6M2_C)
        sc = np.where(g_max == 0.0, np.uint8(48 << 2), sc)  # 1.0 = 0xC0
        scale_c[:, b] = sc
        g_val = LUT_E6M2[sc]

        xn = xb / g_val[:, None]

        # e2 per 8 elements
        n8 = blk_len // 8
        x8 = xn.reshape(N, n8, 8)
        e2b = (np.max(np.abs(x8), axis=-1) > 3.5).astype(np.uint8)
        e2_bits[:, (lo // 8):(hi // 8)] = e2b
        x8_scaled = x8 / np.where(e2b == 1, 2.0, 1.0)[:, :, None]

        # e1 per 4 elements
        n4 = blk_len // 4
        x4 = x8_scaled.reshape(N, n4, 4)
        e1b = (np.max(np.abs(x4), axis=-1) > 1.75).astype(np.uint8)
        e1_bits[:, (lo // 4):(hi // 4)] = e1b
        x4_scaled = x4 / np.where(e1b == 1, 2.0, 1.0)[:, :, None]

        flat = x4_scaled.reshape(N, blk_len)
        sign = (np.signbit(flat).astype(np.uint8)) << 3
        mag = np.rint(np.clip(np.abs(flat) * 4.0, 0.0, 7.0)).astype(np.uint8)
        nibbles[:, lo:hi] = (sign | mag).astype(np.uint8)

    # Pack e1 bits into little-endian bytes (K // 32 bytes; 4 bits per group -> 2 groups per byte)
    n_e1_bytes = K // 32
    e1_bytes = np.zeros((N, n_e1_bytes), dtype=np.uint8)
    for j in range(K // 4):
        e1_bytes[:, j >> 3] |= e1_bits[:, j] << (j & 7)

    # Pack e2 bits into little-endian bytes (ceil(K / 64) bytes; 2 bits per group)
    n_e2_bytes = (K + 63) // 64
    e2_bytes = np.zeros((N, n_e2_bytes), dtype=np.uint8)
    for j in range(K // 8):
        e2_bytes[:, j >> 3] |= e2_bits[:, j] << (j & 7)

    return pack_u4x2(nibbles), scale_c, e1_bytes, e2_bytes


def quantize_real_slice(fmt: str, A_f32: np.ndarray, B_f32: np.ndarray):
    """Quantize [N, K] real float32 slices into canonical binary arrays for `fmt`."""
    spec = FORMAT_REGISTRY[fmt]
    if fmt == "tf32":
        return f32_to_tf32_u32(A_f32), f32_to_tf32_u32(B_f32), None, None, None, None, None, None
    if fmt == "fp16":
        return f32_to_fp16_u16(A_f32), f32_to_fp16_u16(B_f32), None, None, None, None, None, None
    if fmt == "bf16":
        return f32_to_bf16_u16(A_f32), f32_to_bf16_u16(B_f32), None, None, None, None, None, None
    if fmt == "int8":
        return quantize_int8(A_f32), quantize_int8(B_f32), None, None, None, None, None, None
    if fmt == "mxfp8_e4m3":
        a, sa = quantize_mx_block(A_f32, 32, POS_E4M3_V, POS_E4M3_C, sign_shift=7)
        b, sb = quantize_mx_block(B_f32, 32, POS_E4M3_V, POS_E4M3_C, sign_shift=7)
        return a, b, sa, sb, None, None, None, None
    if fmt == "mxfp8_e5m2":
        a, sa = quantize_mx_block(A_f32, 32, POS_E5M2_V, POS_E5M2_C, sign_shift=7)
        b, sb = quantize_mx_block(B_f32, 32, POS_E5M2_V, POS_E5M2_C, sign_shift=7)
        return a, b, sa, sb, None, None, None, None
    if fmt == "mxfp6_e3m2":
        a, sa = quantize_mx_block(A_f32, 32, POS_E3M2_V, POS_E3M2_C, sign_shift=5)
        b, sb = quantize_mx_block(B_f32, 32, POS_E3M2_V, POS_E3M2_C, sign_shift=5)
        return (a << 2).astype(np.uint8), (b << 2).astype(np.uint8), sa, sb, None, None, None, None
    if fmt == "mxfp6_e2m3":
        a, sa = quantize_mx_block(A_f32, 32, POS_E2M3_V, POS_E2M3_C, sign_shift=5)
        b, sb = quantize_mx_block(B_f32, 32, POS_E2M3_V, POS_E2M3_C, sign_shift=5)
        return (a << 2).astype(np.uint8), (b << 2).astype(np.uint8), sa, sb, None, None, None, None
    if fmt == "mxfp4_e2m1":
        a, sa = quantize_mx_block(A_f32, 32, POS_E2M1_V, POS_E2M1_C, sign_shift=3, pack4=True)
        b, sb = quantize_mx_block(B_f32, 32, POS_E2M1_V, POS_E2M1_C, sign_shift=3, pack4=True)
        return a, b, sa, sb, None, None, None, None
    if fmt == "nvfp4_e2m1":
        a, sa = quantize_nvfp4_block(A_f32)
        b, sb = quantize_nvfp4_block(B_f32)
        return a, b, sa, sb, None, None, None, None
    if fmt == "hif4":
        a, sa, e1a, e2a = quantize_hif4_arbitrary_k(A_f32)
        b, sb, e1b, e2b = quantize_hif4_arbitrary_k(B_f32)
        return a, b, sa, sb, e1a, e1b, e2a, e2b
    raise ValueError(f"Unsupported format: {fmt}")


def _unit_scale_code(fmt: str) -> int:
    sf = FORMAT_REGISTRY[fmt]["scale_fmt"]
    if sf == "ue8m0":
        return 127
    if sf == "ue4m3":
        return 0x38
    if sf == "hif4_e6m2":
        return 48 << 2  # 0xC0
    return 0


def _nan_scale_code(fmt: str) -> int:
    sf = FORMAT_REGISTRY[fmt]["scale_fmt"]
    if sf == "ue8m0":
        return 0xFF
    if sf == "ue4m3":
        return 0x7F
    if sf == "hif4_e6m2":
        return 0xFF
    return 0


def _encode_codes(codes: np.ndarray, fmt: str) -> np.ndarray:
    st = FORMAT_REGISTRY[fmt]["storage"]
    if st == "u32":
        return (codes.astype(np.uint32) << 13)
    if st == "u16":
        return codes.astype(np.uint16)
    if st == "u8":
        return codes.astype(np.uint8)
    if st == "u8_high6":
        return ((codes & 0x3F) << 2).astype(np.uint8)
    if st == "u4x2":
        return pack_u4x2(codes.astype(np.uint8))
    raise ValueError(f"Unsupported storage: {st}")


def _neg_zero_code(fmt: str) -> int:
    spec = FORMAT_REGISTRY[fmt]
    if fmt == "hif4":
        return 0x8
    return 1 << (spec["eb"] + spec["sb"])


def _rand_finite_codes(rng: np.random.Generator, shape, fmt: str) -> np.ndarray:
    if fmt == "hif4":
        s = rng.integers(0, 2, size=shape, dtype=np.uint32)
        m = rng.integers(1, 8, size=shape, dtype=np.uint32)
        return (s << 3) | m
    spec = FORMAT_REGISTRY[fmt]
    eb, sb = spec["eb"], spec["sb"]
    all_e = (1 << eb) - 1
    max_f = (1 << sb) - 1
    s = rng.integers(0, 2, size=shape, dtype=np.uint32)
    if spec["has_inf"]:
        e = rng.integers(1, all_e, size=shape, dtype=np.uint32)
        f = rng.integers(0, max_f + 1, size=shape, dtype=np.uint32)
    elif spec["has_nan"]:
        e = rng.integers(1, all_e + 1, size=shape, dtype=np.uint32)
        f = rng.integers(0, max_f + 1, size=shape, dtype=np.uint32)
        f = np.where((e == all_e) & (f == max_f), max_f - 1, f)
    else:
        e = rng.integers(1, all_e + 1, size=shape, dtype=np.uint32)
        f = rng.integers(0, max_f + 1, size=shape, dtype=np.uint32)
    return (s << (eb + sb)) | (e << sb) | f


def _rand_subnorm_codes(rng: np.random.Generator, shape, fmt: str) -> np.ndarray:
    if fmt == "hif4":
        s = rng.integers(0, 2, size=shape, dtype=np.uint32)
        return (s << 3) | np.uint32(1)
    spec = FORMAT_REGISTRY[fmt]
    eb, sb = spec["eb"], spec["sb"]
    max_f = (1 << sb) - 1
    s = rng.integers(0, 2, size=shape, dtype=np.uint32)
    f = rng.integers(1, max_f + 1, size=shape, dtype=np.uint32)
    return (s << (eb + sb)) | f


def _rand_valid_scales(rng: np.random.Generator, shape, fmt: str, lo_delta: int = -12, hi_delta: int = 12) -> np.ndarray:
    sf = FORMAT_REGISTRY[fmt]["scale_fmt"]
    if sf == "ue8m0":
        return rng.integers(127 + lo_delta, 127 + hi_delta + 1, size=shape, dtype=np.uint8)
    if sf == "ue4m3":
        # Unsigned E4M3 codes in [0x10..0x60] (normal finite scales)
        return rng.integers(0x18, 0x58, size=shape, dtype=np.uint8)
    if sf == "hif4_e6m2":
        lo_e = max(4, 48 + lo_delta)
        hi_e = min(60, 48 + hi_delta)
        e = rng.integers(lo_e, hi_e + 1, size=shape, dtype=np.uint8)
        m = rng.integers(0, 4, size=shape, dtype=np.uint8)
        return ((e << 2) | m).astype(np.uint8)
    return np.zeros(shape, dtype=np.uint8)


def _gen_fp_stress_1024(rng: np.random.Generator, fmt: str, k: int):
    """
    Build 1,024 targeted native-K structural & edge-case vectors for floating format `fmt`.
      [0..255]   (256) normals:    single-group isolation sweep across g = 0..G-1
      [256..511] (256) normals:    full-G simultaneous mixed-sign random accumulation
      [512..639] (128) cancel:     cross-group opposite-sign cancellation (lower vs upper group)
      [640..767] (128) wide_scale (scaled) or swamping (unscaled): upper-group E_max dominance
      [768..831]  (64) zeros:      exact +/-0 including all-negative-zero across all G groups + C
      [832..895]  (64) infinities: Inf / max-finite injected into upper & random groups
      [896..959]  (64) nans:       payload NaN / scale NaN injected into upper & random groups
      [960..1023] (64) subnormals: subnormals / minimal magnitudes across all G groups
    """
    spec = FORMAT_REGISTRY[fmt]
    G = groups_for_format_k(fmt, k)
    epg = k // G
    has_scale = spec["scale_fmt"] is not None
    nb = (k + spec["block_size"] - 1) // spec["block_size"] if has_scale else 0
    is_hif4 = (fmt == "hif4")

    N = STRESS_CASES
    a_codes = np.zeros((N, k), dtype=np.uint32)
    b_codes = np.zeros((N, k), dtype=np.uint32)
    c_init = np.zeros(N, dtype=np.float32)
    cats = np.empty(N, dtype=np.uint8)

    unit_sc = _unit_scale_code(fmt)
    nan_sc = _nan_scale_code(fmt)
    sa = np.full((N, nb), unit_sc, dtype=np.uint8) if has_scale else None
    sb = np.full((N, nb), unit_sc, dtype=np.uint8) if has_scale else None
    e1a = np.zeros((N, k // 32), dtype=np.uint8) if is_hif4 else None
    e1b = np.zeros((N, k // 32), dtype=np.uint8) if is_hif4 else None
    e2a = np.zeros((N, (k + 63) // 64), dtype=np.uint8) if is_hif4 else None
    e2b = np.zeros((N, (k + 63) // 64), dtype=np.uint8) if is_hif4 else None

    nz = _neg_zero_code(fmt)

    # 1) [0..255] Single-group isolation sweep across every g = 0..G-1
    cats[0:256] = CAT_TO_ID["normals"]
    a_codes[0:256] = nz
    b_codes[0:256] = 0
    for i in range(256):
        g = i % G
        lo, hi = g * epg, (g + 1) * epg
        a_codes[i, lo:hi] = _rand_finite_codes(rng, (epg,), fmt)
        b_codes[i, lo:hi] = _rand_finite_codes(rng, (epg,), fmt)
        if has_scale:
            blk = lo // spec["block_size"]
            sa[i, blk] = _rand_valid_scales(rng, (1,), fmt, -8, 8)[0]
            sb[i, blk] = _rand_valid_scales(rng, (1,), fmt, -8, 8)[0]
        if is_hif4:
            # Put random e1/e2 specifically on group g's nibble/2-bit slot
            byte_e1 = (g * 4) >> 3
            shift_e1 = (g * 4) & 7
            e1a[i, byte_e1] |= (rng.integers(0, 16) << shift_e1)
            e1b[i, byte_e1] |= (rng.integers(0, 16) << shift_e1)
            byte_e2 = (g * 2) >> 3
            shift_e2 = (g * 2) & 7
            e2a[i, byte_e2] |= (rng.integers(0, 4) << shift_e2)
            e2b[i, byte_e2] |= (rng.integers(0, 4) << shift_e2)
        if i & 1:
            c_init[i] = np.float32(rng.normal(0.0, 2.0))

    # 2) [256..511] Full-G simultaneous mixed-sign random stress
    cats[256:512] = CAT_TO_ID["normals"]
    a_codes[256:512] = _rand_finite_codes(rng, (256, k), fmt)
    b_codes[256:512] = _rand_finite_codes(rng, (256, k), fmt)
    if has_scale:
        sa[256:512] = _rand_valid_scales(rng, (256, nb), fmt, -10, 10)
        sb[256:512] = _rand_valid_scales(rng, (256, nb), fmt, -10, 10)
    if is_hif4:
        e1a[256:512] = rng.integers(0, 256, size=(256, k // 32), dtype=np.uint8)
        e1b[256:512] = rng.integers(0, 256, size=(256, k // 32), dtype=np.uint8)
        e2a[256:512] = rng.integers(0, 256, size=(256, (k + 63) // 64), dtype=np.uint8)
        e2b[256:512] = rng.integers(0, 256, size=(256, (k + 63) // 64), dtype=np.uint8)
        # Mask unused high e2 bits for K=96 (12 bits valid in 2 bytes)
        valid_e2_bits = k // 8
        if valid_e2_bits % 8 != 0:
            mask = (1 << (valid_e2_bits % 8)) - 1
            e2a[256:512, -1] &= mask
            e2b[256:512, -1] &= mask
    c_init[256:512] = rng.normal(0.0, 4.0, size=256).astype(np.float32)

    # 3) [512..639] Cross-group opposite-sign cancellation (lower half vs upper half)
    cats[512:640] = CAT_TO_ID["cancel"]
    half_k = k // 2
    a_half = _rand_finite_codes(rng, (128, half_k), fmt)
    b_half = _rand_finite_codes(rng, (128, half_k), fmt)
    sign_bit = np.uint32(1 << (3 if is_hif4 else (spec["eb"] + spec["sb"])))
    a_codes[512:640, :half_k] = a_half
    a_codes[512:640, half_k:] = a_half ^ sign_bit  # exact opposite sign on upper groups!
    b_codes[512:640, :half_k] = b_half
    b_codes[512:640, half_k:] = b_half
    if has_scale:
        if nb >= 2:
            sc_a = _rand_valid_scales(rng, (128, nb // 2), fmt, -4, 6)
            sc_b = _rand_valid_scales(rng, (128, nb // 2), fmt, -4, 6)
            sa[512:640, :nb // 2] = sc_a
            sa[512:640, nb - nb // 2:] = sc_a
            sb[512:640, :nb // 2] = sc_b
            sb[512:640, nb - nb // 2:] = sc_b
        else:
            sa[512:640] = _rand_valid_scales(rng, (128, nb), fmt, -4, 6)
            sb[512:640] = _rand_valid_scales(rng, (128, nb), fmt, -4, 6)
    # Small residual in C to reveal cancellation accuracy
    c_init[512:640] = (rng.uniform(-1.0, 1.0, size=128) * np.exp2(rng.integers(-14, -2, size=128))).astype(np.float32)

    # 4) [640..767] Upper-group dominance / wide scale
    cats[640:768] = CAT_TO_ID["wide_scale"] if has_scale else CAT_TO_ID["swamping"]
    a_codes[640:768] = _rand_finite_codes(rng, (128, k), fmt)
    b_codes[640:768] = _rand_finite_codes(rng, (128, k), fmt)
    if has_scale:
        # Low blocks get small scales; upper blocks get large scales so upper groups win E_max
        mid_b = max(1, nb // 2)
        sa[640:768, :mid_b] = _rand_valid_scales(rng, (128, mid_b), fmt, -24, -10)
        sb[640:768, :mid_b] = _rand_valid_scales(rng, (128, mid_b), fmt, -24, -10)
        if nb > mid_b:
            sa[640:768, mid_b:] = _rand_valid_scales(rng, (128, nb - mid_b), fmt, 10, 24)
            sb[640:768, mid_b:] = _rand_valid_scales(rng, (128, nb - mid_b), fmt, 10, 24)
        else:
            sa[640:768] = _rand_valid_scales(rng, (128, nb), fmt, 10, 24)
            sb[640:768] = _rand_valid_scales(rng, (128, nb), fmt, -24, -10)
    else:
        c_init[640:768] = (rng.choice([-1.0, 1.0], size=128) * np.exp2(rng.integers(15, 28, size=128))).astype(np.float32)
    if has_scale:
        c_init[640:768] = rng.normal(0.0, 1.0, size=128).astype(np.float32)

    # 5) [768..831] Exact zeros (half all-negative-zero across all G groups + C=-0.0!)
    cats[768:832] = CAT_TO_ID["zeros"]
    for i in range(64):
        idx = 768 + i
        if i < 32:
            # All products = -0.0 and C = -0.0 -> output MUST be -0.0
            a_codes[idx] = nz
            b_codes[idx] = 0
            c_init[idx] = np.float32(-0.0)
        else:
            # Mixed +/-0 across all groups
            a_codes[idx] = np.where(rng.integers(0, 2, size=k) == 1, nz, 0)
            b_codes[idx] = np.where(rng.integers(0, 2, size=k) == 1, nz, 0)
            c_init[idx] = np.float32(-0.0 if (i & 1) else 0.0)

    # 6) [832..895] Infinities / large finite in upper & random groups
    cats[832:896] = CAT_TO_ID["infinities"]
    a_codes[832:896] = _rand_finite_codes(rng, (64, k), fmt)
    b_codes[832:896] = _rand_finite_codes(rng, (64, k), fmt)
    if spec["has_inf"]:
        inf_pos = ((1 << spec["eb"]) - 1) << spec["sb"]
        inf_neg = inf_pos | sign_bit
        for i in range(64):
            idx = 832 + i
            # Inject Inf specifically in upper group g >= G//2
            g = G // 2 + (i % (G - G // 2))
            pos = g * epg + (i % epg)
            a_codes[idx, pos] = inf_neg if (i & 1) else inf_pos
            if i % 4 == 0:
                # +Inf + -Inf -> Invalid NaN across two groups!
                pos2 = (i % (G // 2)) * epg
                a_codes[idx, pos2] = inf_pos if (i & 1) else inf_neg
    else:
        # Formats without Inf: push C = +/-Inf on half, huge scale overflow on half
        for i in range(64):
            idx = 832 + i
            if i < 32:
                c_init[idx] = np.float32(np.inf if (i & 1) else -np.inf)
            elif has_scale and spec["scale_fmt"] == "ue8m0":
                sa[idx, -1] = 250
                sb[idx, -1] = 250

    # 7) [896..959] NaNs (payload NaN or scale NaN specifically in upper groups)
    cats[896:960] = CAT_TO_ID["nans"]
    a_codes[896:960] = _rand_finite_codes(rng, (64, k), fmt)
    b_codes[896:960] = _rand_finite_codes(rng, (64, k), fmt)
    for i in range(64):
        idx = 896 + i
        if has_scale and (i < 32 or not spec["has_nan"]):
            # Inject NaN scale into upper block nb-1
            blk = nb - 1 - (i % nb)
            if i & 1:
                sa[idx, blk] = nan_sc
            else:
                sb[idx, blk] = nan_sc
        elif spec["has_nan"]:
            all_e = (1 << spec["eb"]) - 1
            max_f = (1 << spec["sb"]) - 1
            nan_c = (all_e << spec["sb"]) | max_f
            g = G // 2 + (i % (G - G // 2))
            a_codes[idx, g * epg + (i % epg)] = nan_c
        else:
            c_init[idx] = np.float32(np.nan)

    # 8) [960..1023] Subnormals / tiny magnitudes across all G groups
    cats[960:1024] = CAT_TO_ID["subnormals"]
    a_codes[960:1024] = _rand_subnorm_codes(rng, (64, k), fmt)
    b_codes[960:1024] = _rand_subnorm_codes(rng, (64, k), fmt)
    if has_scale:
        sa[960:1024] = _rand_valid_scales(rng, (64, nb), fmt, -18, -6)
        sb[960:1024] = _rand_valid_scales(rng, (64, nb), fmt, -18, -6)
    c_init[960:1024] = np.float32(0.0)

    a_out = _encode_codes(a_codes, fmt)
    b_out = _encode_codes(b_codes, fmt)
    return a_out, b_out, c_init, cats, sa, sb, e1a, e1b, e2a, e2b


def _gen_int8_stress_1024(rng: np.random.Generator, k: int = 32):
    G = 4
    epg = 8
    N = STRESS_CASES
    a = np.zeros((N, k), dtype=np.int8)
    b = np.zeros((N, k), dtype=np.int8)
    c = np.zeros(N, dtype=np.int32)
    cats = np.empty(N, dtype=np.uint8)

    # [0..255] single-group isolation
    cats[0:256] = CAT_TO_ID["normals"]
    for i in range(256):
        g = i % G
        a[i, g * epg:(g + 1) * epg] = rng.integers(-128, 128, size=epg, dtype=np.int8)
        b[i, g * epg:(g + 1) * epg] = rng.integers(-128, 128, size=epg, dtype=np.int8)
        c[i] = rng.integers(-100000, 100000, dtype=np.int32)

    # [256..767] full-4G mixed-sign random (including INT8 extremes -128)
    cats[256:768] = CAT_TO_ID["normals"]
    a[256:768] = rng.integers(-128, 128, size=(512, k), dtype=np.int8)
    b[256:768] = rng.integers(-128, 128, size=(512, k), dtype=np.int8)
    c[256:768] = rng.integers(-1000000, 1000000, size=512, dtype=np.int32)

    # [768..895] exact cancellation
    cats[768:896] = CAT_TO_ID["cancel"]
    ah = rng.integers(-127, 128, size=(128, k // 2), dtype=np.int8)
    bh = rng.integers(-127, 128, size=(128, k // 2), dtype=np.int8)
    a[768:896, :k // 2] = ah
    a[768:896, k // 2:] = -ah
    b[768:896, :k // 2] = bh
    b[768:896, k // 2:] = bh
    c[768:896] = rng.integers(-16, 17, size=128, dtype=np.int32)

    # [896..1023] exact zeros
    cats[896:1024] = CAT_TO_ID["zeros"]
    return a, b, c, cats


def write_dataset(out_dir: Path, a, b, c, cats, sa=None, sb=None, e1a=None, e1b=None, e2a=None, e2b=None):
    out_dir.mkdir(parents=True, exist_ok=True)
    files = ["a_data.bin", "b_data.bin", "c_init.bin", "category_id.bin"]
    np.ascontiguousarray(a).tofile(out_dir / "a_data.bin")
    np.ascontiguousarray(b).tofile(out_dir / "b_data.bin")
    np.ascontiguousarray(c).tofile(out_dir / "c_init.bin")
    np.ascontiguousarray(cats).tofile(out_dir / "category_id.bin")
    if sa is not None:
        np.ascontiguousarray(sa).tofile(out_dir / "a_scale.bin")
        np.ascontiguousarray(sb).tofile(out_dir / "b_scale.bin")
        files += ["a_scale.bin", "b_scale.bin"]
    if e1a is not None:
        np.ascontiguousarray(e1a).tofile(out_dir / "a_e1.bin")
        np.ascontiguousarray(e1b).tofile(out_dir / "b_e1.bin")
        np.ascontiguousarray(e2a).tofile(out_dir / "a_e2.bin")
        np.ascontiguousarray(e2b).tofile(out_dir / "b_e2.bin")
        files += ["a_e1.bin", "b_e1.bin", "a_e2.bin", "b_e2.bin"]
    return files


def main():
    pool = np.load(QWEN_K256_POOL)
    A_pool_f32 = bf16_u16_to_f32(pool["A_bf16_u16"])  # [1024, 256]
    B_pool_f32 = bf16_u16_to_f32(pool["B_bf16_u16"])  # [1024, 256]
    C_pool_f32 = pool["C_fp32"].astype(np.float32)    # [1024]
    assert A_pool_f32.shape == (POWER_CASES, 256), f"Unexpected pool shape {A_pool_f32.shape}"

    rng = np.random.default_rng(SEED)
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    manifest = {
        "version": "dataset_power_multik_v1",
        "seed": SEED,
        "qwen3_source": str(QWEN_K256_POOL),
        "power_slice": {"start": 0, "count": POWER_CASES, "category": "real_qwen3_8b"},
        "stress_slice": {"start": POWER_CASES, "count": STRESS_CASES},
        "categories": CATEGORIES,
        "datasets": {},
    }

    for fmt, k_list in DATASET_SPECS:
        spec = FORMAT_REGISTRY[fmt]
        for k in k_list:
            key = f"{fmt}_K{k}"
            subdir = f"{fmt}/K{k}"
            G = groups_for_format_k(fmt, k)
            out_dir = OUT_ROOT / fmt / f"K{k}"

            # Part 1: 1,024 unified power cases from exact same K=256 Qwen3-8B pool prefix [:, :K]
            a_p, b_p, sa_p, sb_p, e1a_p, e1b_p, e2a_p, e2b_p = quantize_real_slice(
                fmt, A_pool_f32[:, :k], B_pool_f32[:, :k]
            )
            cats_p = np.full(POWER_CASES, CAT_TO_ID["real_qwen3_8b"], dtype=np.uint8)

            if fmt == "int8":
                c_p = np.rint(np.clip(C_pool_f32 * 64.0, -1e6, 1e6)).astype(np.int32)
                a_s, b_s, c_s, cats_s = _gen_int8_stress_1024(rng, k)
                sa_s = sb_s = e1a_s = e1b_s = e2a_s = e2b_s = None
            else:
                c_p = C_pool_f32.copy()
                a_s, b_s, c_s, cats_s, sa_s, sb_s, e1a_s, e1b_s, e2a_s, e2b_s = _gen_fp_stress_1024(rng, fmt, k)

            a_all = np.concatenate([a_p, a_s], axis=0)
            b_all = np.concatenate([b_p, b_s], axis=0)
            c_all = np.concatenate([c_p, c_s], axis=0)
            cats_all = np.concatenate([cats_p, cats_s], axis=0)
            sa_all = np.concatenate([sa_p, sa_s], axis=0) if sa_p is not None else None
            sb_all = np.concatenate([sb_p, sb_s], axis=0) if sb_p is not None else None
            e1a_all = np.concatenate([e1a_p, e1a_s], axis=0) if e1a_p is not None else None
            e1b_all = np.concatenate([e1b_p, e1b_s], axis=0) if e1b_p is not None else None
            e2a_all = np.concatenate([e2a_p, e2a_s], axis=0) if e2a_p is not None else None
            e2b_all = np.concatenate([e2b_p, e2b_s], axis=0) if e2b_p is not None else None

            files = write_dataset(
                out_dir, a_all, b_all, c_all, cats_all,
                sa_all, sb_all, e1a_all, e1b_all, e2a_all, e2b_all,
            )

            cat_counts = {}
            for cid, cname in enumerate(CATEGORIES):
                cnt = int(np.sum(cats_all == cid))
                if cnt > 0:
                    cat_counts[cname] = cnt

            entry = {
                "format": fmt,
                "k": k,
                "subdir": subdir,
                "groups": G,
                "n_cases": TOTAL_CASES,
                "power_cases": POWER_CASES,
                "stress_cases": STRESS_CASES,
                "payload_bytes": int(a_all.nbytes // TOTAL_CASES),
                "scale_bytes": int(sa_all.nbytes // TOTAL_CASES) if sa_all is not None else 0,
                "e1_bytes": int(e1a_all.nbytes // TOTAL_CASES) if e1a_all is not None else 0,
                "e2_bytes": int(e2a_all.nbytes // TOTAL_CASES) if e2a_all is not None else 0,
                "storage": spec["storage"],
                "block_size": spec["block_size"],
                "scale_fmt": spec["scale_fmt"],
                "out_dtype": spec["out_dtype"],
                "files": files,
                "category_counts": cat_counts,
            }
            manifest["datasets"][key] = entry
            with open(out_dir / "meta.json", "w") as mf:
                json.dump(entry, mf, indent=2)
            print(f"  [gen] {subdir:18s} G={G:2d} N={TOTAL_CASES} payload={entry['payload_bytes']:3d}B scale={entry['scale_bytes']:2d}B e1={entry['e1_bytes']}B e2={entry['e2_bytes']}B")

    with open(OUT_ROOT / "manifest.json", "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"[gen_power_multik] Generated {len(manifest['datasets'])} unified datasets under {OUT_ROOT}")


if __name__ == "__main__":
    main()
