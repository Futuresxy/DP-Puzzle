#!/usr/bin/env python3
"""
Bit-exact format specifications, encoders, and quantizers for all 12 DP formats:
  TF32, FP16, BF16,
  MXFP8 (E4M3, E5M2), MXFP6 (E3M2, E2M3),
  MXFP4 (E2M1), NVFP4 (E2M1, block E4M3 scale only, no global FP32 scale),
  HiF4 (S1P2 + group-64 E6M2 scale + 16x e1 + 8x e2),
  INT8, UINT8.
"""

import numpy as np

FORMAT_REGISTRY = {
    "tf32": {
        "family": "T", "k": 8, "elem_bits": 32, "storage": "u32",
        "block_size": 0, "scale_fmt": None, "out_dtype": "fp32", "nv_b200": True,
        "eb": 8, "sb": 10, "has_inf": True, "has_nan": True, "has_subnorm": True,
    },
    "fp16": {
        "family": "H", "k": 16, "elem_bits": 16, "storage": "u16",
        "block_size": 0, "scale_fmt": None, "out_dtype": "fp32", "nv_b200": True,
        "eb": 5, "sb": 10, "has_inf": True, "has_nan": True, "has_subnorm": True,
    },
    "bf16": {
        "family": "H", "k": 16, "elem_bits": 16, "storage": "u16",
        "block_size": 0, "scale_fmt": None, "out_dtype": "fp32", "nv_b200": True,
        "eb": 8, "sb": 7, "has_inf": True, "has_nan": True, "has_subnorm": True,
    },
    "mxfp8_e4m3": {
        "family": "Q", "k": 32, "elem_bits": 8, "storage": "u8",
        "block_size": 32, "scale_fmt": "ue8m0", "out_dtype": "fp32", "nv_b200": True,
        "eb": 4, "sb": 3, "has_inf": False, "has_nan": True, "has_subnorm": True,
    },
    "mxfp8_e5m2": {
        "family": "Q", "k": 32, "elem_bits": 8, "storage": "u8",
        "block_size": 32, "scale_fmt": "ue8m0", "out_dtype": "fp32", "nv_b200": True,
        "eb": 5, "sb": 2, "has_inf": True, "has_nan": True, "has_subnorm": True,
    },
    "mxfp6_e3m2": {
        "family": "Q", "k": 32, "elem_bits": 6, "storage": "u8_high6",
        "block_size": 32, "scale_fmt": "ue8m0", "out_dtype": "fp32", "nv_b200": True,
        "eb": 3, "sb": 2, "has_inf": False, "has_nan": False, "has_subnorm": True,
    },
    "mxfp6_e2m3": {
        "family": "Q", "k": 32, "elem_bits": 6, "storage": "u8_high6",
        "block_size": 32, "scale_fmt": "ue8m0", "out_dtype": "fp32", "nv_b200": True,
        "eb": 2, "sb": 3, "has_inf": False, "has_nan": False, "has_subnorm": True,
    },
    "mxfp4_e2m1": {
        "family": "E", "k": 64, "elem_bits": 4, "storage": "u4x2",
        "block_size": 32, "scale_fmt": "ue8m0", "out_dtype": "fp32", "nv_b200": True,
        "eb": 2, "sb": 1, "has_inf": False, "has_nan": False, "has_subnorm": True,
    },
    "nvfp4_e2m1": {
        "family": "E", "k": 64, "elem_bits": 4, "storage": "u4x2",
        "block_size": 16, "scale_fmt": "ue4m3", "out_dtype": "fp32", "nv_b200": True,
        "eb": 2, "sb": 1, "has_inf": False, "has_nan": False, "has_subnorm": True,
    },
    "hif4": {
        "family": "E", "k": 64, "elem_bits": 4, "storage": "u4x2",
        "block_size": 64, "scale_fmt": "hif4_e6m2", "out_dtype": "fp32", "nv_b200": False,
        "eb": 0, "sb": 2, "has_inf": False, "has_nan": False, "has_subnorm": False,
    },
    "int8": {
        "family": "I", "k": 32, "elem_bits": 8, "storage": "i8",
        "block_size": 0, "scale_fmt": None, "out_dtype": "int32", "nv_b200": True,
    },
    "uint8": {
        "family": "I", "k": 32, "elem_bits": 8, "storage": "u8",
        "block_size": 0, "scale_fmt": None, "out_dtype": "int32", "nv_b200": True,
    },
}

CATEGORIES = [
    "zeros",          # 0
    "infinities",     # 1
    "nans",           # 2
    "normals",        # 3
    "subnormals",     # 4
    "real_qwen3_8b",  # 5
    "cancel",         # 6
    "swamping",       # 7
    "wide_scale",     # 8
]
CAT_TO_ID = {name: i for i, name in enumerate(CATEGORIES)}


# ---------- Lookup tables for small FP formats ----------

def _build_fp_lut(eb: int, sb: int, has_inf: bool, has_nan: bool) -> np.ndarray:
    """Return float64 value table for all 2^(1+eb+sb) codes."""
    nbits = 1 + eb + sb
    n = 1 << nbits
    bias = (1 << (eb - 1)) - 1
    all_e = (1 << eb) - 1
    max_f = (1 << sb) - 1
    lut = np.empty(n, dtype=np.float64)
    for code in range(n):
        s = -1.0 if ((code >> (eb + sb)) & 1) else 1.0
        e = (code >> sb) & all_e
        f = code & max_f
        if has_nan and not has_inf:
            # E4M3: only E=all_e, F=max_f is NaN
            if e == all_e and f == max_f:
                lut[code] = np.nan
            elif e == 0:
                lut[code] = s * (f / (1 << sb)) * (2.0 ** (1 - bias))
            else:
                lut[code] = s * (1.0 + f / (1 << sb)) * (2.0 ** (e - bias))
        elif has_inf:
            if e == all_e:
                lut[code] = np.nan if f != 0 else s * np.inf
            elif e == 0:
                lut[code] = s * (f / (1 << sb)) * (2.0 ** (1 - bias))
            else:
                lut[code] = s * (1.0 + f / (1 << sb)) * (2.0 ** (e - bias))
        else:
            # No Inf, No NaN (FP6 E3M2/E2M3, FP4 E2M1)
            if e == 0:
                lut[code] = s * (f / (1 << sb)) * (2.0 ** (1 - bias))
            else:
                lut[code] = s * (1.0 + f / (1 << sb)) * (2.0 ** (e - bias))
    return lut


LUT_E4M3 = _build_fp_lut(4, 3, has_inf=False, has_nan=True)
LUT_E5M2 = _build_fp_lut(5, 2, has_inf=True, has_nan=True)
LUT_E3M2 = _build_fp_lut(3, 2, has_inf=False, has_nan=False)
LUT_E2M3 = _build_fp_lut(2, 3, has_inf=False, has_nan=False)
LUT_E2M1 = _build_fp_lut(2, 1, has_inf=False, has_nan=False)

# Positive finite sorted tables for fast RNE quantization
def _pos_finite_table(lut: np.ndarray):
    half = len(lut) // 2
    vals = lut[:half]
    mask = np.isfinite(vals)
    codes = np.arange(half, dtype=np.uint8)[mask]
    return vals[mask], codes

POS_E4M3_V, POS_E4M3_C = _pos_finite_table(LUT_E4M3)
POS_E5M2_V, POS_E5M2_C = _pos_finite_table(LUT_E5M2)
POS_E3M2_V, POS_E3M2_C = _pos_finite_table(LUT_E3M2)
POS_E2M3_V, POS_E2M3_C = _pos_finite_table(LUT_E2M3)
POS_E2M1_V, POS_E2M1_C = _pos_finite_table(LUT_E2M1)

# HiF4 E6M2 unsigned scale table (bias=48, no subnormal, 0xFF=NaN)
LUT_E6M2 = np.empty(256, dtype=np.float64)
for _c in range(255):
    _e = (_c >> 2) - 48
    _m = 1.0 + (_c & 3) * 0.25
    LUT_E6M2[_c] = _m * (2.0 ** _e)
LUT_E6M2[255] = np.nan
POS_E6M2_V = LUT_E6M2[:255]
POS_E6M2_C = np.arange(255, dtype=np.uint8)


# ---------- Bit-level helpers ----------

def bf16_u16_to_f32(u16: np.ndarray) -> np.ndarray:
    u32 = u16.astype(np.uint32) << 16
    return u32.view(np.float32)


def f32_to_bf16_u16(x: np.ndarray) -> np.ndarray:
    """Round-to-nearest-even float32 -> bf16 uint16."""
    u32 = np.asarray(x, dtype=np.float32).view(np.uint32)
    is_nan = (u32 & 0x7FFFFFFF) > 0x7F800000
    lsb = (u32 >> 16) & 1
    rounded = (u32 + np.uint32(0x7FFF) + lsb) >> 16
    out = rounded.astype(np.uint16)
    out = np.where(is_nan, np.uint16(0x7FC0), out)
    return out


def f32_to_tf32_u32(x: np.ndarray) -> np.ndarray:
    """Round-to-nearest-even float32 -> tf32 (stored in u32 with low 13 bits = 0)."""
    u32 = np.asarray(x, dtype=np.float32).view(np.uint32)
    is_nan = (u32 & 0x7FFFFFFF) > 0x7F800000
    is_inf = (u32 & 0x7FFFFFFF) == 0x7F800000
    lsb = (u32 >> 13) & 1
    rounded = (u32 + np.uint32(0x0FFF) + lsb) & np.uint32(0xFFFFE000)
    out = np.where(is_nan, np.uint32(0x7FC00000), np.where(is_inf, u32, rounded))
    return out


def f32_to_fp16_u16(x: np.ndarray) -> np.ndarray:
    return np.asarray(x, dtype=np.float16).view(np.uint16)


def quantize_pos_rne(abs_x: np.ndarray, pos_v: np.ndarray, pos_c: np.ndarray) -> np.ndarray:
    """Vectorized RNE quantization of non-negative finite floats onto sorted pos_v."""
    clipped = np.clip(abs_x, pos_v[0], pos_v[-1])
    idx = np.searchsorted(pos_v, clipped, side="left")
    idx = np.clip(idx, 1, len(pos_v) - 1)
    lo = pos_v[idx - 1]
    hi = pos_v[idx]
    d_lo = clipped - lo
    d_hi = hi - clipped
    # Tie -> even code
    choose_hi = (d_hi < d_lo) | ((d_hi == d_lo) & ((pos_c[idx] & 1) == 0))
    chosen = np.where(choose_hi, pos_c[idx], pos_c[idx - 1])
    # Handle exact 0 -> code 0
    chosen = np.where(clipped == 0.0, pos_c[0], chosen)
    return chosen


def quantize_signed_small_fp(x: np.ndarray, pos_v: np.ndarray, pos_c: np.ndarray, sign_shift: int) -> np.ndarray:
    x64 = np.asarray(x, dtype=np.float64)
    sign = (np.signbit(x64).astype(np.uint8)) << sign_shift
    mag_c = quantize_pos_rne(np.abs(x64), pos_v, pos_c)
    return (sign | mag_c).astype(np.uint8)


def pack_u4x2(nibbles: np.ndarray) -> np.ndarray:
    """Pack [..., K] uint8 (low 4 bits valid) -> [..., K//2] uint8 (even=low, odd=high)."""
    assert nibbles.shape[-1] % 2 == 0
    lo = nibbles[..., 0::2] & 0x0F
    hi = (nibbles[..., 1::2] & 0x0F) << 4
    return (lo | hi).astype(np.uint8)


def unpack_u4x2(packed: np.ndarray) -> np.ndarray:
    out = np.empty(packed.shape[:-1] + (packed.shape[-1] * 2,), dtype=np.uint8)
    out[..., 0::2] = packed & 0x0F
    out[..., 1::2] = (packed >> 4) & 0x0F
    return out


# ---------- Block-Scaled Quantizers (Real Model -> MX / NVFP4 / HiF4 / INT) ----------

def quantize_mx_block(
    x_f32: np.ndarray,
    block_size: int,
    pos_v: np.ndarray,
    pos_c: np.ndarray,
    sign_shift: int,
    pack4: bool = False,
):
    """
    OCP MX v1.0 quantization along last axis.
    x_f32: [N, K]
    Returns (data_bytes, scale_ue8m0 [N, K//block_size]).
    """
    N, K = x_f32.shape
    nb = K // block_size
    xb = x_f32.astype(np.float64).reshape(N, nb, block_size)
    max_abs = np.max(np.abs(xb), axis=-1)  # [N, nb]
    fmt_max = float(pos_v[-1])
    # OCP shared exponent: largest power of 2 such that max_abs / 2^e <= fmt_max
    # e = floor(log2(max_abs)) - floor(log2(fmt_max))
    max_exp_fmt = int(np.floor(np.log2(fmt_max)))
    with np.errstate(divide="ignore"):
        raw_exp = np.floor(np.log2(np.where(max_abs > 0, max_abs, 1.0))).astype(np.int32)
    shared_exp = np.where(max_abs > 0, raw_exp - max_exp_fmt, 0)
    scale_u8 = np.clip(shared_exp + 127, 0, 254).astype(np.uint8)
    scale_val = np.exp2(scale_u8.astype(np.float64) - 127.0)[..., None]
    scaled = xb / scale_val
    codes = quantize_signed_small_fp(scaled, pos_v, pos_c, sign_shift).reshape(N, K)
    if pack4:
        codes = pack_u4x2(codes)
    return codes, scale_u8


def quantize_nvfp4_block(x_f32: np.ndarray):
    """
    NVFP4 block quantization (block_size=16, unsigned E4M3 block scale, NO global FP32 scale).
    x_f32: [N, 64]
    Returns (data_u4x2 [N, 32], scale_ue4m3 [N, 4]).
    """
    N, K = x_f32.shape
    nb = K // 16
    xb = x_f32.astype(np.float64).reshape(N, nb, 16)
    max_abs = np.max(np.abs(xb), axis=-1)  # [N, nb]
    # E2M1 max = 6.0; choose block scale in unsigned E4M3 (max 448.0, min positive subnorm 2^-9)
    desired_scale = max_abs / 6.0
    # Clamp minimum non-zero scale to avoid 0/0; if block is all-zero, scale=1.0 (code 0x38)
    scale_c = quantize_pos_rne(desired_scale, POS_E4M3_V, POS_E4M3_C)
    scale_c = np.where((max_abs > 0) & (scale_c == 0), np.uint8(1), scale_c)
    scale_c = np.where(max_abs == 0, np.uint8(0x38), scale_c)  # 1.0 in E4M3
    scale_val = LUT_E4M3[scale_c][..., None]
    scaled = xb / scale_val
    codes = quantize_signed_small_fp(scaled, POS_E2M1_V, POS_E2M1_C, sign_shift=3).reshape(N, K)
    return pack_u4x2(codes), scale_c.astype(np.uint8)


def quantize_hif4_group64(x_f32: np.ndarray):
    """
    HiF4 quantization (Group=64):
      - Group scale: Unsigned E6M2 (bias=48, max=2^15*1.5, min=2^-48)
      - Level-2 exp e2 (1 bit per 8 elems -> 8 bits/vector)
      - Level-1 exp e1 (1 bit per 4 elems -> 16 bits/vector)
      - Element: S1P2 sign-magnitude (bit3=sign, bits2:0=mag in 0..7 => mag*0.25)
    Returns (data_u4x2 [N, 32], scale_e6m2 [N, 1], e1_u16 [N], e2_u8 [N]).
    """
    N, K = x_f32.shape
    assert K == 64
    x64 = x_f32.astype(np.float64)
    # Max representable magnitude with e2=1, e1=1, mag=7 is 1.75 * 2 * 2 = 7.0
    g_max = np.max(np.abs(x64), axis=-1)  # [N]
    desired_g = g_max / 7.0
    # Pick E6M2 scale >= desired_g (or closest)
    scale_c = quantize_pos_rne(desired_g, POS_E6M2_V, POS_E6M2_C)
    scale_c = np.where(g_max == 0, np.uint8(48 << 2), scale_c)  # 1.0 = exp 48, m 0
    g_val = LUT_E6M2[scale_c]  # [N]

    # Normalize by group scale -> now in [-7.0, 7.0]
    xn = x64 / g_val[:, None]

    # Determine e2 per 8-element subgroup (max with e2=0 is 1.75*2 = 3.5)
    x8 = xn.reshape(N, 8, 8)
    max8 = np.max(np.abs(x8), axis=-1)  # [N, 8]
    e2_bits = (max8 > 3.5).astype(np.uint8)  # [N, 8]
    x8_scaled = x8 / np.where(e2_bits == 1, 2.0, 1.0)[:, :, None]

    # Determine e1 per 4-element subgroup (max with e1=0 is 1.75)
    x4 = x8_scaled.reshape(N, 16, 4)
    max4 = np.max(np.abs(x4), axis=-1)  # [N, 16]
    e1_bits = (max4 > 1.75).astype(np.uint8)  # [N, 16]
    x4_scaled = x4 / np.where(e1_bits == 1, 2.0, 1.0)[:, :, None]

    # Quantize to S1P2: mag in 0..7 representing mag * 0.25
    flat = x4_scaled.reshape(N, 64)
    sign = (np.signbit(flat).astype(np.uint8)) << 3
    mag = np.rint(np.clip(np.abs(flat) * 4.0, 0.0, 7.0)).astype(np.uint8)
    nibbles = (sign | mag).astype(np.uint8)

    # Pack e1_bits [N, 16] -> uint16, e2_bits [N, 8] -> uint8
    e1_u16 = np.zeros(N, dtype=np.uint16)
    for b in range(16):
        e1_u16 |= e1_bits[:, b].astype(np.uint16) << b
    e2_u8 = np.zeros(N, dtype=np.uint8)
    for b in range(8):
        e2_u8 |= e2_bits[:, b].astype(np.uint8) << b

    return pack_u4x2(nibbles), scale_c[:, None].astype(np.uint8), e1_u16, e2_u8


def quantize_int8(x_f32: np.ndarray) -> np.ndarray:
    """Symmetric per-row quantization into signed int8 [-127, 127]."""
    max_abs = np.max(np.abs(x_f32), axis=-1, keepdims=True)
    scale = np.where(max_abs > 0, max_abs / 127.0, 1.0)
    q = np.rint(np.clip(x_f32 / scale, -127.0, 127.0)).astype(np.int8)
    return q


def quantize_uint8(x_f32: np.ndarray) -> np.ndarray:
    """Asymmetric per-row quantization into uint8 [0, 255]."""
    xmin = np.min(x_f32, axis=-1, keepdims=True)
    xmax = np.max(x_f32, axis=-1, keepdims=True)
    span = xmax - xmin
    scale = np.where(span > 0, span / 255.0, 1.0)
    q = np.rint(np.clip((x_f32 - xmin) / scale, 0.0, 255.0)).astype(np.uint8)
    return q
