#!/usr/bin/env python3
"""
Generate unified binary test datasets for all 12 DP formats under:
  /home/songxy/workspace/DP-Puzzel/test/testdata_arch/data/dataset_v1/

Each format uses its native single-instruction K length:
  TF32: 8 | FP16, BF16: 16 | MXFP8, MXFP6, INT8, UINT8: 32 | MXFP4, NVFP4, HiF4: 64
"""

import json
from pathlib import Path
import numpy as np

from formats import (
    CATEGORIES,
    CAT_TO_ID,
    FORMAT_REGISTRY,
    LUT_E2M1,
    LUT_E2M3,
    LUT_E3M2,
    LUT_E4M3,
    LUT_E5M2,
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
    bf16_u16_to_f32,
    f32_to_bf16_u16,
    f32_to_fp16_u16,
    f32_to_tf32_u32,
    pack_u4x2,
    quantize_hif4_group64,
    quantize_int8,
    quantize_mx_block,
    quantize_nvfp4_block,
    quantize_signed_small_fp,
    quantize_uint8,
)

BASE_DIR = Path("/home/songxy/workspace/DP-Puzzel/test/testdata_arch")
QWEN_POOL = BASE_DIR / "data/qwen3_8b_raw/qwen3_8b_bf16_pool.npz"
OUT_ROOT = BASE_DIR / "data/dataset_v1"

SEED = 20261201

COUNTS_FP = {
    "zeros": 500,
    "infinities": 500,
    "nans": 500,
    "normals": 6000,
    "subnormals": 3000,
    "real_qwen3_8b": 10000,
    "cancel": 3000,
    "swamping": 3000,
}
COUNT_WIDE_SCALE = 3000

COUNTS_INT = {
    "zeros": 500,
    "normals": 6000,
    "real_qwen3_8b": 10000,
    "cancel": 3000,
    "swamping": 3000,
}


def _pack_generic_fp(sign: np.ndarray, exp: np.ndarray, frac: np.ndarray, eb: int, sb: int) -> np.ndarray:
    return ((sign.astype(np.uint32) << (eb + sb)) | (exp.astype(np.uint32) << sb) | frac.astype(np.uint32))


def _encode_to_storage(codes_u32: np.ndarray, fmt: str) -> np.ndarray:
    spec = FORMAT_REGISTRY[fmt]
    st = spec["storage"]
    if st == "u32":
        # TF32 lives in top 19 bits of FP32
        return (codes_u32.astype(np.uint32) << 13)
    if st == "u16":
        return codes_u32.astype(np.uint16)
    if st == "u8":
        return codes_u32.astype(np.uint8)
    if st == "u8_high6":
        return ((codes_u32 & 0x3F) << 2).astype(np.uint8)
    if st == "u4x2":
        return pack_u4x2(codes_u32.astype(np.uint8))
    raise ValueError(f"Unsupported storage {st}")


def _gen_raw_fp_codes(rng: np.random.Generator, shape, fmt: str, mode: str) -> np.ndarray:
    """Generate raw unsigned codes of width (1+eb+sb) for standard/MX/NV float formats."""
    spec = FORMAT_REGISTRY[fmt]
    eb, sb = spec["eb"], spec["sb"]
    all_e = (1 << eb) - 1
    max_f = (1 << sb) - 1
    bias = (1 << (eb - 1)) - 1
    has_inf = spec["has_inf"]
    has_nan = spec["has_nan"]

    s = rng.integers(0, 2, size=shape, dtype=np.uint32)

    if mode == "zeros":
        return _pack_generic_fp(s, np.zeros(shape, dtype=np.uint32), np.zeros(shape, dtype=np.uint32), eb, sb)

    if mode == "infinities":
        if has_inf:
            e = np.full(shape, all_e, dtype=np.uint32)
            f = np.zeros(shape, dtype=np.uint32)
        else:
            # No Inf -> max finite
            e = np.full(shape, all_e, dtype=np.uint32)
            f = np.full(shape, max_f - 1 if has_nan else max_f, dtype=np.uint32)
        return _pack_generic_fp(s, e, f, eb, sb)

    if mode == "nans":
        if has_nan and not has_inf:
            # E4M3: only all_e, max_f is NaN
            e = np.full(shape, all_e, dtype=np.uint32)
            f = np.full(shape, max_f, dtype=np.uint32)
            return _pack_generic_fp(s, e, f, eb, sb)
        elif has_nan and has_inf:
            e = np.full(shape, all_e, dtype=np.uint32)
            qbit = 1 << (sb - 1)
            # Mix qNaN and sNaN payloads
            f = rng.integers(1, max_f + 1, size=shape, dtype=np.uint32)
            mask_q = rng.integers(0, 2, size=shape, dtype=np.uint32) == 1
            f = np.where(mask_q, f | qbit, f)
            return _pack_generic_fp(s, e, f, eb, sb)
        else:
            # Format has no data NaN (FP6/FP4); return normals (NaN injected via Scale or C)
            mode = "normals_vortex"

    if mode == "subnormals":
        e = np.zeros(shape, dtype=np.uint32)
        pick = rng.integers(0, 3, size=shape)
        f_rand = rng.integers(1, max_f + 1, size=shape, dtype=np.uint32)
        f = np.where(pick == 0, 1, np.where(pick == 1, max_f, f_rand)).astype(np.uint32)
        return _pack_generic_fp(s, e, f, eb, sb)

    if mode == "normals_vortex":
        # Vortex-style mix: min normal, max finite, near-1, random exponent
        max_norm_e = all_e if (not has_inf) else (all_e - 1)
        pick = rng.integers(0, 5, size=shape)
        e_rand = rng.integers(1, max_norm_e + 1, size=shape, dtype=np.uint32)
        f_rand = rng.integers(0, max_f + 1, size=shape, dtype=np.uint32)
        e = np.where(pick == 0, 1, np.where(pick == 1, max_norm_e, np.where(pick == 2, bias, e_rand))).astype(np.uint32)
        f = np.where(pick == 1, max_f - 1 if (has_nan and not has_inf) else max_f, f_rand).astype(np.uint32)
        # Ensure E4M3 never accidentally hits NaN (all_e, max_f)
        if has_nan and not has_inf:
            bad = (e == all_e) & (f == max_f)
            f = np.where(bad, max_f - 1, f)
        return _pack_generic_fp(s, e, f, eb, sb)

    raise ValueError(f"Unknown mode {mode}")


def _quantize_float_array(x_f32: np.ndarray, fmt: str):
    """Quantize [N, K] float32 array into format-native storage + optional scales/meta."""
    if fmt == "tf32":
        return f32_to_tf32_u32(x_f32), None, None, None
    if fmt == "fp16":
        return f32_to_fp16_u16(x_f32), None, None, None
    if fmt == "bf16":
        return f32_to_bf16_u16(x_f32), None, None, None
    if fmt == "mxfp8_e4m3":
        d, sc = quantize_mx_block(x_f32, 32, POS_E4M3_V, POS_E4M3_C, sign_shift=7, pack4=False)
        return d, sc, None, None
    if fmt == "mxfp8_e5m2":
        d, sc = quantize_mx_block(x_f32, 32, POS_E5M2_V, POS_E5M2_C, sign_shift=7, pack4=False)
        return d, sc, None, None
    if fmt == "mxfp6_e3m2":
        d, sc = quantize_mx_block(x_f32, 32, POS_E3M2_V, POS_E3M2_C, sign_shift=5, pack4=False)
        return ((d & 0x3F) << 2).astype(np.uint8), sc, None, None
    if fmt == "mxfp6_e2m3":
        d, sc = quantize_mx_block(x_f32, 32, POS_E2M3_V, POS_E2M3_C, sign_shift=5, pack4=False)
        return ((d & 0x3F) << 2).astype(np.uint8), sc, None, None
    if fmt == "mxfp4_e2m1":
        d, sc = quantize_mx_block(x_f32, 32, POS_E2M1_V, POS_E2M1_C, sign_shift=3, pack4=True)
        return d, sc, None, None
    if fmt == "nvfp4_e2m1":
        d, sc = quantize_nvfp4_block(x_f32)
        return d, sc, None, None
    if fmt == "hif4":
        return quantize_hif4_group64(x_f32)
    raise ValueError(fmt)


def _default_scales(rng: np.random.Generator, n: int, fmt: str, mode: str = "normal"):
    """Generate scale arrays for scaled formats when constructing synthetic bit-level cases."""
    spec = FORMAT_REGISTRY[fmt]
    sf = spec["scale_fmt"]
    if sf is None:
        return None, None, None, None, None, None
    nb = spec["k"] // spec["block_size"]

    if sf == "ue8m0":
        if mode == "normal":
            # Moderate exponents around 2^-10 .. 2^+10 (bias 127)
            sa = rng.integers(117, 138, size=(n, nb), dtype=np.uint8)
            sb = rng.integers(117, 138, size=(n, nb), dtype=np.uint8)
        elif mode == "subnormal":
            sa = rng.integers(55, 85, size=(n, nb), dtype=np.uint8)
            sb = rng.integers(55, 85, size=(n, nb), dtype=np.uint8)
        elif mode == "inf":
            sa = rng.integers(185, 220, size=(n, nb), dtype=np.uint8)
            sb = rng.integers(185, 220, size=(n, nb), dtype=np.uint8)
        elif mode == "nan":
            sa = rng.integers(120, 135, size=(n, nb), dtype=np.uint8)
            sb = rng.integers(120, 135, size=(n, nb), dtype=np.uint8)
            # Inject 0xFF (UE8M0 NaN) in half of cases
            half = n // 2
            sa[:half, 0] = 0xFF
            sb[half:, -1] = 0xFF
        elif mode == "wide":
            sa = rng.integers(120, 135, size=(n, nb), dtype=np.uint8)
            sb = rng.integers(120, 135, size=(n, nb), dtype=np.uint8)
            if nb >= 2:
                # Huge gap between block 0 and block 1
                delta = rng.integers(10, 28, size=(n,), dtype=np.int32)
                sa[:, 0] = np.clip(127 + delta, 0, 254).astype(np.uint8)
                sa[:, 1] = np.clip(127 - delta, 0, 254).astype(np.uint8)
            else:
                sa[:, 0] = rng.integers(100, 160, size=(n,), dtype=np.uint8)
                sb[:, 0] = rng.integers(100, 160, size=(n,), dtype=np.uint8)
        elif mode == "unity":
            sa = np.full((n, nb), 127, dtype=np.uint8)
            sb = np.full((n, nb), 127, dtype=np.uint8)
        return sa, sb, None, None, None, None

    if sf == "ue4m3":
        # Unsigned E4M3: 0x00..0x7E finite, 0x7F NaN, 0x38 = 1.0
        if mode == "normal":
            sa = rng.integers(0x18, 0x58, size=(n, nb), dtype=np.uint8)
            sb = rng.integers(0x18, 0x58, size=(n, nb), dtype=np.uint8)
        elif mode == "subnormal":
            sa = rng.integers(0x01, 0x10, size=(n, nb), dtype=np.uint8)
            sb = rng.integers(0x01, 0x10, size=(n, nb), dtype=np.uint8)
        elif mode == "inf":
            sa = np.full((n, nb), 0x7E, dtype=np.uint8)
            sb = np.full((n, nb), 0x7E, dtype=np.uint8)
        elif mode == "nan":
            sa = rng.integers(0x28, 0x48, size=(n, nb), dtype=np.uint8)
            sb = rng.integers(0x28, 0x48, size=(n, nb), dtype=np.uint8)
            half = n // 2
            sa[:half, 0] = 0x7F
            sb[half:, -1] = 0x7F
        elif mode == "wide":
            # 4 blocks with wide dynamic range across E4M3 (0x01=2^-9 .. 0x7E=448)
            sa = rng.integers(0x01, 0x7F, size=(n, nb), dtype=np.uint8)
            sb = rng.integers(0x01, 0x7F, size=(n, nb), dtype=np.uint8)
            sa[:, 0] = rng.integers(0x68, 0x7F, size=(n,), dtype=np.uint8)  # large
            sa[:, 1] = rng.integers(0x01, 0x10, size=(n,), dtype=np.uint8)  # tiny
        elif mode == "unity":
            sa = np.full((n, nb), 0x38, dtype=np.uint8)
            sb = np.full((n, nb), 0x38, dtype=np.uint8)
        return sa, sb, None, None, None, None

    if sf == "hif4_e6m2":
        # Unsigned E6M2: bias=48, 0x00..0xFE finite, 0xFF=NaN, 0xC0=(48<<2)=1.0
        e1_a = rng.integers(0, 65536, size=(n,), dtype=np.uint16)
        e1_b = rng.integers(0, 65536, size=(n,), dtype=np.uint16)
        e2_a = rng.integers(0, 256, size=(n,), dtype=np.uint8)
        e2_b = rng.integers(0, 256, size=(n,), dtype=np.uint8)
        if mode == "normal":
            sa = rng.integers(40 << 2, 56 << 2, size=(n, 1), dtype=np.uint8)
            sb = rng.integers(40 << 2, 56 << 2, size=(n, 1), dtype=np.uint8)
        elif mode == "subnormal":
            sa = rng.integers(0, 12 << 2, size=(n, 1), dtype=np.uint8)
            sb = rng.integers(0, 12 << 2, size=(n, 1), dtype=np.uint8)
        elif mode == "inf":
            sa = np.full((n, 1), 0xFE, dtype=np.uint8)
            sb = np.full((n, 1), 0xFE, dtype=np.uint8)
        elif mode == "nan":
            sa = rng.integers(44 << 2, 52 << 2, size=(n, 1), dtype=np.uint8)
            sb = rng.integers(44 << 2, 52 << 2, size=(n, 1), dtype=np.uint8)
            half = n // 2
            sa[:half, 0] = 0xFF
            sb[half:, 0] = 0xFF
        elif mode == "wide":
            sa = rng.integers(0, 0xFF, size=(n, 1), dtype=np.uint8)
            sb = rng.integers(0, 0xFF, size=(n, 1), dtype=np.uint8)
        elif mode == "unity":
            sa = np.full((n, 1), 48 << 2, dtype=np.uint8)
            sb = np.full((n, 1), 48 << 2, dtype=np.uint8)
            e1_a[:] = 0; e1_b[:] = 0; e2_a[:] = 0; e2_b[:] = 0
        return sa, sb, e1_a, e1_b, e2_a, e2_b

    raise ValueError(sf)


def _gen_hif4_nibbles(rng: np.random.Generator, n: int, mode: str) -> np.ndarray:
    """Generate raw S1P2 4-bit codes [n, 64] as uint8 (0..15)."""
    s = rng.integers(0, 2, size=(n, 64), dtype=np.uint8) << 3
    if mode == "zeros":
        return s  # ±0
    if mode == "subnormals":
        mag = np.full((n, 64), 1, dtype=np.uint8)  # smallest non-zero 0.25
        return s | mag
    if mode == "infinities":
        mag = np.full((n, 64), 7, dtype=np.uint8)  # max 1.75
        return s | mag
    mag = rng.integers(0, 8, size=(n, 64), dtype=np.uint8)
    return s | mag


def generate_float_format(fmt: str, qwen_A_f32: np.ndarray, qwen_B_f32: np.ndarray, qwen_C_f32: np.ndarray):
    spec = FORMAT_REGISTRY[fmt]
    K = spec["k"]
    is_scaled = spec["scale_fmt"] is not None
    is_hif4 = (fmt == "hif4")
    rng = np.random.default_rng(SEED + sum(ord(c) * (i + 1) for i, c in enumerate(fmt)))

    chunks_A, chunks_B, chunks_C, chunks_cat = [], [], [], []
    chunks_sa, chunks_sb = [], []
    chunks_e1a, chunks_e1b, chunks_e2a, chunks_e2b = [], [], [], []

    def add_chunk(cat_name, A, B, C, sa=None, sb=None, e1a=None, e1b=None, e2a=None, e2b=None):
        n = A.shape[0]
        chunks_A.append(A)
        chunks_B.append(B)
        chunks_C.append(C.astype(np.float32))
        chunks_cat.append(np.full(n, CAT_TO_ID[cat_name], dtype=np.uint8))
        if is_scaled:
            chunks_sa.append(sa)
            chunks_sb.append(sb)
        if is_hif4:
            chunks_e1a.append(e1a)
            chunks_e1b.append(e1b)
            chunks_e2a.append(e2a)
            chunks_e2b.append(e2b)

    # 0. zeros
    n = COUNTS_FP["zeros"]
    if is_hif4:
        A_raw = _gen_hif4_nibbles(rng, n, "zeros")
        B_raw = _gen_hif4_nibbles(rng, n, "normals")
        # Half B also zero, half sparse
        B_raw[: n // 2] = _gen_hif4_nibbles(rng, n // 2, "zeros")
        A = pack_u4x2(A_raw); B = pack_u4x2(B_raw)
    else:
        A_c = _gen_raw_fp_codes(rng, (n, K), fmt, "zeros")
        B_c = _gen_raw_fp_codes(rng, (n, K), fmt, "normals_vortex")
        B_c[: n // 2] = _gen_raw_fp_codes(rng, (n // 2, K), fmt, "zeros")
        # Quarter: A has sparse non-zeros, B has zeros at those positions
        mask = rng.random((n // 4, K)) < 0.3
        A_norm = _gen_raw_fp_codes(rng, (n // 4, K), fmt, "normals_vortex")
        A_c[n // 2 : 3 * n // 4] = np.where(mask, A_norm, A_c[n // 2 : 3 * n // 4])
        B_c[n // 2 : 3 * n // 4] = np.where(mask, _gen_raw_fp_codes(rng, (n // 4, K), fmt, "zeros"), B_c[n // 2 : 3 * n // 4])
        A = _encode_to_storage(A_c, fmt); B = _encode_to_storage(B_c, fmt)
    C = np.where(rng.integers(0, 2, size=n) == 0, np.float32(0.0), np.float32(-0.0))
    sa, sb, e1a, e1b, e2a, e2b = _default_scales(rng, n, fmt, "normal")
    add_chunk("zeros", A, B, C, sa, sb, e1a, e1b, e2a, e2b)

    # 1. infinities (or max-finite overflow boundary for no-Inf formats)
    n = COUNTS_FP["infinities"]
    if is_hif4:
        A = pack_u4x2(_gen_hif4_nibbles(rng, n, "infinities"))
        B = pack_u4x2(_gen_hif4_nibbles(rng, n, "infinities"))
    else:
        A_c = _gen_raw_fp_codes(rng, (n, K), fmt, "normals_vortex")
        B_c = _gen_raw_fp_codes(rng, (n, K), fmt, "normals_vortex")
        A_inf = _gen_raw_fp_codes(rng, (n, K), fmt, "infinities")
        B_inf = _gen_raw_fp_codes(rng, (n, K), fmt, "infinities")
        # Inject inf/max into 1..4 positions per vector, plus some all-inf/max
        for i in range(n):
            if i < n // 4:
                A_c[i, 0] = A_inf[i, 0]
            elif i < n // 2:
                A_c[i, 0] = A_inf[i, 0]
                B_c[i, 0] = _gen_raw_fp_codes(rng, (1,), fmt, "zeros")[0]  # 0 * Inf -> NaN
            elif i < 3 * n // 4:
                A_c[i, 0] = A_inf[i, 0]; A_c[i, 1] = A_inf[i, 1]
                B_c[i, 0] = B_inf[i, 0]; B_c[i, 1] = B_inf[i, 1]
            else:
                A_c[i] = A_inf[i]; B_c[i] = B_inf[i]
        A = _encode_to_storage(A_c, fmt); B = _encode_to_storage(B_c, fmt)
    C = np.zeros(n, dtype=np.float32)
    C[n // 2 : 3 * n // 4] = np.where(rng.integers(0, 2, size=n // 4) == 0, np.inf, -np.inf).astype(np.float32)
    sa, sb, e1a, e1b, e2a, e2b = _default_scales(rng, n, fmt, "inf")
    add_chunk("infinities", A, B, C, sa, sb, e1a, e1b, e2a, e2b)

    # 2. nans
    n = COUNTS_FP["nans"]
    if is_hif4:
        A = pack_u4x2(_gen_hif4_nibbles(rng, n, "normals"))
        B = pack_u4x2(_gen_hif4_nibbles(rng, n, "normals"))
    else:
        A_c = _gen_raw_fp_codes(rng, (n, K), fmt, "normals_vortex")
        B_c = _gen_raw_fp_codes(rng, (n, K), fmt, "normals_vortex")
        A_nan = _gen_raw_fp_codes(rng, (n, K), fmt, "nans")
        B_nan = _gen_raw_fp_codes(rng, (n, K), fmt, "nans")
        for i in range(n):
            pos = int(rng.integers(0, K))
            if i % 3 == 0:
                A_c[i, pos] = A_nan[i, pos]
            elif i % 3 == 1:
                B_c[i, pos] = B_nan[i, pos]
        A = _encode_to_storage(A_c, fmt); B = _encode_to_storage(B_c, fmt)
    C = np.zeros(n, dtype=np.float32)
    C[2::3] = np.float32(np.nan)
    sa, sb, e1a, e1b, e2a, e2b = _default_scales(rng, n, fmt, "nan")
    add_chunk("nans", A, B, C, sa, sb, e1a, e1b, e2a, e2b)

    # 3. normals (40% Vortex bit-level + 35% Gaussian + 25% Positive Uniform)
    n = COUNTS_FP["normals"]
    n_vtx = int(n * 0.4)
    n_gau = int(n * 0.35)
    n_uni = n - n_vtx - n_gau

    # 3a. Vortex bit-level normals
    if is_hif4:
        A1 = pack_u4x2(_gen_hif4_nibbles(rng, n_vtx, "normals"))
        B1 = pack_u4x2(_gen_hif4_nibbles(rng, n_vtx, "normals"))
    else:
        A1 = _encode_to_storage(_gen_raw_fp_codes(rng, (n_vtx, K), fmt, "normals_vortex"), fmt)
        B1 = _encode_to_storage(_gen_raw_fp_codes(rng, (n_vtx, K), fmt, "normals_vortex"), fmt)
    C1 = np.where(rng.integers(0, 2, size=n_vtx) == 0, 0.0, rng.normal(0.0, 10.0, size=n_vtx)).astype(np.float32)
    sa1, sb1, e1a1, e1b1, e2a1, e2b1 = _default_scales(rng, n_vtx, fmt, "normal")
    add_chunk("normals", A1, B1, C1, sa1, sb1, e1a1, e1b1, e2a1, e2b1)

    # 3b. Gaussian N(0, 1)
    Ag_f = rng.normal(0.0, 1.0, size=(n_gau, K)).astype(np.float32)
    Bg_f = rng.normal(0.0, 1.0, size=(n_gau, K)).astype(np.float32)
    A2, sa2, e1a2, e2a2 = _quantize_float_array(Ag_f, fmt)
    B2, sb2, e1b2, e2b2 = _quantize_float_array(Bg_f, fmt)
    C2 = np.where(rng.integers(0, 2, size=n_gau) == 0, 0.0, rng.normal(0.0, float(np.sqrt(K)), size=n_gau)).astype(np.float32)
    add_chunk("normals", A2, B2, C2, sa2, sb2, e1a2, e1b2, e2a2, e2b2)

    # 3c. Positive Uniform U(0, 1)
    Au_f = rng.uniform(0.0, 1.0, size=(n_uni, K)).astype(np.float32)
    Bu_f = rng.uniform(0.0, 1.0, size=(n_uni, K)).astype(np.float32)
    A3, sa3, e1a3, e2a3 = _quantize_float_array(Au_f, fmt)
    B3, sb3, e1b3, e2b3 = _quantize_float_array(Bu_f, fmt)
    C3 = np.where(rng.integers(0, 2, size=n_uni) == 0, 0.0, rng.uniform(0.0, float(K), size=n_uni)).astype(np.float32)
    add_chunk("normals", A3, B3, C3, sa3, sb3, e1a3, e1b3, e2a3, e2b3)

    # 4. subnormals
    n = COUNTS_FP["subnormals"]
    if is_hif4:
        A = pack_u4x2(_gen_hif4_nibbles(rng, n, "subnormals"))
        B = pack_u4x2(_gen_hif4_nibbles(rng, n, "subnormals"))
    else:
        A_c = _gen_raw_fp_codes(rng, (n, K), fmt, "subnormals")
        B_c = _gen_raw_fp_codes(rng, (n, K), fmt, "subnormals")
        # Half subnormal * normal
        B_c[n // 2 :] = _gen_raw_fp_codes(rng, (n - n // 2, K), fmt, "normals_vortex")
        A = _encode_to_storage(A_c, fmt); B = _encode_to_storage(B_c, fmt)
    C = np.where(rng.integers(0, 2, size=n) == 0, 0.0, rng.choice([-1.0, 1.0], size=n) * (2.0 ** -130)).astype(np.float32)
    sa, sb, e1a, e1b, e2a, e2b = _default_scales(rng, n, fmt, "subnormal")
    add_chunk("subnormals", A, B, C, sa, sb, e1a, e1b, e2a, e2b)

    # 5. real_qwen3_8b (10,000 real slices from Qwen3-8B)
    Aq = qwen_A_f32[:, :K]
    Bq = qwen_B_f32[:, :K]
    Cq = qwen_C_f32.copy()
    A_q, sa_q, e1a_q, e2a_q = _quantize_float_array(Aq, fmt)
    B_q, sb_q, e1b_q, e2b_q = _quantize_float_array(Bq, fmt)
    add_chunk("real_qwen3_8b", A_q, B_q, Cq, sa_q, sb_q, e1a_q, e1b_q, e2a_q, e2b_q)

    # 6. cancel (Vortex-style catastrophic cancellation + small residual)
    n = COUNTS_FP["cancel"]
    if is_hif4:
        half_k = K // 2
        a_half = _gen_hif4_nibbles(rng, n, "normals")[:, :half_k]
        b_half = _gen_hif4_nibbles(rng, n, "normals")[:, :half_k]
        A_raw = np.empty((n, K), dtype=np.uint8)
        B_raw = np.empty((n, K), dtype=np.uint8)
        A_raw[:, 0::2] = a_half
        A_raw[:, 1::2] = a_half ^ np.uint8(0x08)  # flip sign
        B_raw[:, 0::2] = b_half
        B_raw[:, 1::2] = b_half
        # Keep 1 residual pair non-cancelling in half of cases
        A_raw[n // 2 :, -1] = _gen_hif4_nibbles(rng, n - n // 2, "subnormals")[:, 0]
        A = pack_u4x2(A_raw); B = pack_u4x2(B_raw)
    else:
        sign_bit = np.uint32(1 << (spec["eb"] + spec["sb"]))
        a_half = _gen_raw_fp_codes(rng, (n, K // 2), fmt, "normals_vortex")
        b_half = _gen_raw_fp_codes(rng, (n, K // 2), fmt, "normals_vortex")
        A_c = np.empty((n, K), dtype=np.uint32)
        B_c = np.empty((n, K), dtype=np.uint32)
        A_c[:, 0::2] = a_half
        A_c[:, 1::2] = a_half ^ sign_bit
        B_c[:, 0::2] = b_half
        B_c[:, 1::2] = b_half
        # Half of cases: inject tiny residual in last element so exact sum != 0
        A_c[n // 2 :, -1] = _gen_raw_fp_codes(rng, (n - n // 2,), fmt, "subnormals")
        A = _encode_to_storage(A_c, fmt); B = _encode_to_storage(B_c, fmt)
    C = rng.choice([0.0, 2.0 ** -20, -2.0 ** -20, 2.0 ** -40, 2.0 ** -126], size=n).astype(np.float32)
    sa, sb, e1a, e1b, e2a, e2b = _default_scales(rng, n, fmt, "unity")
    add_chunk("cancel", A, B, C, sa, sb, e1a, e1b, e2a, e2b)

    # 7. swamping (within-vector swamping + large-C swamping)
    n = COUNTS_FP["swamping"]
    half = n // 2
    # 7a. Within-vector swamping (1..2 huge items + rest tiny)
    As1 = rng.normal(0.0, 1.0, size=(half, K)).astype(np.float32)
    Bs1 = rng.normal(0.0, 1.0, size=(half, K)).astype(np.float32)
    # Scale up 1 element by 2^exp_gap
    max_gap = 12 if fmt in ("fp16", "mxfp8_e4m3", "mxfp6_e3m2", "mxfp6_e2m3") else (4 if fmt in ("mxfp4_e2m1", "nvfp4_e2m1", "hif4") else 22)
    gaps = rng.integers(max(2, max_gap // 2), max_gap + 1, size=(half,))
    idx_big = rng.integers(0, K, size=(half,))
    As1[np.arange(half), idx_big] *= np.exp2(gaps).astype(np.float32)
    A_s1, sa_s1, e1a_s1, e2a_s1 = _quantize_float_array(As1, fmt)
    B_s1, sb_s1, e1b_s1, e2b_s1 = _quantize_float_array(Bs1, fmt)
    C_s1 = np.zeros(half, dtype=np.float32)
    add_chunk("swamping", A_s1, B_s1, C_s1, sa_s1, sb_s1, e1a_s1, e1b_s1, e2a_s1, e2b_s1)

    # 7b. Large-C swamping (normal dot product + huge C with exponent gap 10..24)
    n2 = n - half
    As2 = rng.normal(0.0, 1.0, size=(n2, K)).astype(np.float32)
    Bs2 = rng.normal(0.0, 1.0, size=(n2, K)).astype(np.float32)
    A_s2, sa_s2, e1a_s2, e2a_s2 = _quantize_float_array(As2, fmt)
    B_s2, sb_s2, e1b_s2, e2b_s2 = _quantize_float_array(Bs2, fmt)
    c_gaps = rng.integers(10, 25, size=n2)
    c_signs = rng.choice([-1.0, 1.0], size=n2)
    C_s2 = (c_signs * rng.uniform(1.0, 2.0, size=n2) * np.exp2(c_gaps) * np.sqrt(K)).astype(np.float32)
    add_chunk("swamping", A_s2, B_s2, C_s2, sa_s2, sb_s2, e1a_s2, e1b_s2, e2a_s2, e2b_s2)

    # 8. wide_scale (scaled formats only)
    if is_scaled:
        n = COUNT_WIDE_SCALE
        if is_hif4:
            A = pack_u4x2(_gen_hif4_nibbles(rng, n, "normals"))
            B = pack_u4x2(_gen_hif4_nibbles(rng, n, "normals"))
        else:
            A = _encode_to_storage(_gen_raw_fp_codes(rng, (n, K), fmt, "normals_vortex"), fmt)
            B = _encode_to_storage(_gen_raw_fp_codes(rng, (n, K), fmt, "normals_vortex"), fmt)
        sa, sb, e1a, e1b, e2a, e2b = _default_scales(rng, n, fmt, "wide")
        c_exp = rng.integers(-20, 25, size=n)
        C = (rng.choice([-1.0, 1.0], size=n) * rng.uniform(1.0, 2.0, size=n) * np.exp2(c_exp)).astype(np.float32)
        add_chunk("wide_scale", A, B, C, sa, sb, e1a, e1b, e2a, e2b)

    out_dir = OUT_ROOT / fmt
    out_dir.mkdir(parents=True, exist_ok=True)
    A_all = np.concatenate(chunks_A, axis=0)
    B_all = np.concatenate(chunks_B, axis=0)
    C_all = np.concatenate(chunks_C, axis=0)
    cat_all = np.concatenate(chunks_cat, axis=0)

    A_all.tofile(out_dir / "a_data.bin")
    B_all.tofile(out_dir / "b_data.bin")
    C_all.tofile(out_dir / "c_init.bin")
    cat_all.tofile(out_dir / "category_id.bin")

    files = ["a_data.bin", "b_data.bin", "c_init.bin", "category_id.bin"]
    if is_scaled:
        np.concatenate(chunks_sa, axis=0).tofile(out_dir / "a_scale.bin")
        np.concatenate(chunks_sb, axis=0).tofile(out_dir / "b_scale.bin")
        files += ["a_scale.bin", "b_scale.bin"]
    if is_hif4:
        np.concatenate(chunks_e1a, axis=0).tofile(out_dir / "a_e1.bin")
        np.concatenate(chunks_e1b, axis=0).tofile(out_dir / "b_e1.bin")
        np.concatenate(chunks_e2a, axis=0).tofile(out_dir / "a_e2.bin")
        np.concatenate(chunks_e2b, axis=0).tofile(out_dir / "b_e2.bin")
        files += ["a_e1.bin", "b_e1.bin", "a_e2.bin", "b_e2.bin"]

    cat_counts = {CATEGORIES[i]: int(np.sum(cat_all == i)) for i in range(len(CATEGORIES)) if np.any(cat_all == i)}
    return {
        "n_cases": int(A_all.shape[0]),
        "k": K,
        "storage": spec["storage"],
        "block_size": spec["block_size"],
        "scale_fmt": spec["scale_fmt"],
        "out_dtype": spec["out_dtype"],
        "nv_b200": spec["nv_b200"],
        "files": files,
        "category_counts": cat_counts,
    }


def generate_int_format(fmt: str, qwen_A_f32: np.ndarray, qwen_B_f32: np.ndarray):
    spec = FORMAT_REGISTRY[fmt]
    K = spec["k"]
    is_signed = (fmt == "int8")
    dtype = np.int8 if is_signed else np.uint8
    lo, hi = (-128, 128) if is_signed else (0, 256)
    rng = np.random.default_rng(SEED + sum(ord(c) * (i + 1) for i, c in enumerate(fmt)))

    chunks_A, chunks_B, chunks_C, chunks_cat = [], [], [], []

    def add_chunk(cat_name, A, B, C):
        chunks_A.append(A.astype(dtype))
        chunks_B.append(B.astype(dtype))
        chunks_C.append(C.astype(np.int32))
        chunks_cat.append(np.full(A.shape[0], CAT_TO_ID[cat_name], dtype=np.uint8))

    # 0. zeros
    n = COUNTS_INT["zeros"]
    A = np.zeros((n, K), dtype=dtype)
    B = rng.integers(lo, hi, size=(n, K), dtype=np.int32).astype(dtype)
    B[: n // 2] = 0
    C = np.zeros(n, dtype=np.int32)
    add_chunk("zeros", A, B, C)

    # 3. normals (full range + boundary min/max)
    n = COUNTS_INT["normals"]
    A = rng.integers(lo, hi, size=(n, K), dtype=np.int32).astype(dtype)
    B = rng.integers(lo, hi, size=(n, K), dtype=np.int32).astype(dtype)
    # Boundary stress: max*max and min*min
    A[:200] = hi - 1; B[:200] = hi - 1
    if is_signed:
        A[200:400] = -128; B[200:400] = -128
        A[400:600] = -128; B[400:600] = 127
    C = np.where(rng.integers(0, 2, size=n) == 0, 0, rng.integers(-100000, 100000, size=n)).astype(np.int32)
    add_chunk("normals", A, B, C)

    # 5. real_qwen3_8b
    Aq = qwen_A_f32[:, :K]
    Bq = qwen_B_f32[:, :K]
    A = quantize_int8(Aq) if is_signed else quantize_uint8(Aq)
    B = quantize_int8(Bq) if is_signed else quantize_uint8(Bq)
    C = np.where(rng.integers(0, 2, size=A.shape[0]) == 0, 0, rng.integers(-50000, 50000, size=A.shape[0])).astype(np.int32)
    add_chunk("real_qwen3_8b", A, B, C)

    # 6. cancel (symmetric cancelling for int8; near-zero C cancellation for uint8)
    n = COUNTS_INT["cancel"]
    if is_signed:
        a_h = rng.integers(-127, 128, size=(n, K // 2), dtype=np.int32)
        b_h = rng.integers(-127, 128, size=(n, K // 2), dtype=np.int32)
        A = np.empty((n, K), dtype=np.int8)
        B = np.empty((n, K), dtype=np.int8)
        A[:, 0::2] = a_h; A[:, 1::2] = -a_h
        B[:, 0::2] = b_h; B[:, 1::2] = b_h
        C = rng.integers(-5, 6, size=n, dtype=np.int32)
    else:
        A = rng.integers(0, 256, size=(n, K), dtype=np.int32).astype(np.uint8)
        B = rng.integers(0, 256, size=(n, K), dtype=np.int32).astype(np.uint8)
        dot = np.sum(A.astype(np.int64) * B.astype(np.int64), axis=1)
        C = (-dot + rng.integers(-5, 6, size=n)).astype(np.int32)
    add_chunk("cancel", A, B, C)

    # 7. swamping (large int32 C near ±2^30 without overflow)
    n = COUNTS_INT["swamping"]
    A = rng.integers(lo, hi, size=(n, K), dtype=np.int32).astype(dtype)
    B = rng.integers(lo, hi, size=(n, K), dtype=np.int32).astype(dtype)
    C = rng.integers(-(1 << 29), (1 << 29), size=n, dtype=np.int32)
    add_chunk("swamping", A, B, C)

    out_dir = OUT_ROOT / fmt
    out_dir.mkdir(parents=True, exist_ok=True)
    A_all = np.concatenate(chunks_A, axis=0)
    B_all = np.concatenate(chunks_B, axis=0)
    C_all = np.concatenate(chunks_C, axis=0)
    cat_all = np.concatenate(chunks_cat, axis=0)

    A_all.tofile(out_dir / "a_data.bin")
    B_all.tofile(out_dir / "b_data.bin")
    C_all.tofile(out_dir / "c_init.bin")
    cat_all.tofile(out_dir / "category_id.bin")

    cat_counts = {CATEGORIES[i]: int(np.sum(cat_all == i)) for i in range(len(CATEGORIES)) if np.any(cat_all == i)}
    return {
        "n_cases": int(A_all.shape[0]),
        "k": K,
        "storage": spec["storage"],
        "block_size": 0,
        "scale_fmt": None,
        "out_dtype": "int32",
        "nv_b200": True,
        "files": ["a_data.bin", "b_data.bin", "c_init.bin", "category_id.bin"],
        "category_counts": cat_counts,
    }


def main():
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    pool = np.load(QWEN_POOL)
    qwen_A_f32 = bf16_u16_to_f32(pool["A_bf16_u16"])
    qwen_B_f32 = bf16_u16_to_f32(pool["B_bf16_u16"])
    qwen_C_f32 = pool["C_fp32"].astype(np.float32)

    manifest = {
        "version": "dataset_v1",
        "seed": SEED,
        "qwen3_source": str(QWEN_POOL),
        "categories": CATEGORIES,
        "formats": {},
    }
    total_cases = 0
    for fmt, spec in FORMAT_REGISTRY.items():
        if spec["out_dtype"] == "int32":
            info = generate_int_format(fmt, qwen_A_f32, qwen_B_f32)
        else:
            info = generate_float_format(fmt, qwen_A_f32, qwen_B_f32, qwen_C_f32)
        manifest["formats"][fmt] = info
        total_cases += info["n_cases"]
        print(f"  [{fmt:11s}] K={info['k']:2d} | cases={info['n_cases']:6d} | nv_b200={str(info['nv_b200']):5s} | files={len(info['files'])}")

    manifest["total_cases"] = total_cases
    with open(OUT_ROOT / "manifest.json", "w") as f:
        json.dump(manifest, f, indent=2)
    print(f"[gen_dataset] Done! Total cases across {len(FORMAT_REGISTRY)} formats: {total_cases}")


if __name__ == "__main__":
    main()
