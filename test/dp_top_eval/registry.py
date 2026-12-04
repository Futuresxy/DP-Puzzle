"""Format registry, parameter bounds, and binary dataset validation for dp_top."""
from dataclasses import dataclass
from pathlib import Path
import json
from typing import Dict, List, Optional, Tuple


# Matches test/testdata_arch/scripts/eval_accuracy.py default filename
DUT_OUT_FILENAME = "dut_out.bin"


@dataclass(frozen=True)
class FormatInfo:
    name: str
    dt_code: int
    scale_type: str
    c_dtype: str          # "fp32" or "int32"
    k_elems: int
    payload_bytes: int    # bytes per case in a_data.bin / b_data.bin (K_FP16=16)
    scale_bytes: int      # bytes per case in a_scale.bin / b_scale.bin (0, 1, 2, 4)
    has_hif4_meta: bool
    conversion_note: str


SUPPORTED_FORMATS: Dict[str, FormatInfo] = {
    "tf32": FormatInfo(
        name="tf32", dt_code=0, scale_type="NONE", c_dtype="fp32",
        k_elems=8, payload_bytes=32, scale_bytes=0, has_hif4_meta=False,
        conversion_note="u32[8] passthrough (low 13 bits masked to 0)",
    ),
    "fp16": FormatInfo(
        name="fp16", dt_code=1, scale_type="NONE", c_dtype="fp32",
        k_elems=16, payload_bytes=32, scale_bytes=0, has_hif4_meta=False,
        conversion_note="u16[16] little-endian passthrough",
    ),
    "bf16": FormatInfo(
        name="bf16", dt_code=2, scale_type="NONE", c_dtype="fp32",
        k_elems=16, payload_bytes=32, scale_bytes=0, has_hif4_meta=False,
        conversion_note="u16[16] little-endian passthrough",
    ),
    "mxfp8_e4m3": FormatInfo(
        name="mxfp8_e4m3", dt_code=3, scale_type="E8M0", c_dtype="fp32",
        k_elems=32, payload_bytes=32, scale_bytes=1, has_hif4_meta=False,
        conversion_note="u8[32] passthrough; 1B UE8M0 scale -> 4 groups [s,s,s,s]",
    ),
    "mxfp8_e5m2": FormatInfo(
        name="mxfp8_e5m2", dt_code=4, scale_type="E8M0", c_dtype="fp32",
        k_elems=32, payload_bytes=32, scale_bytes=1, has_hif4_meta=False,
        conversion_note="u8[32] passthrough; 1B UE8M0 scale -> 4 groups [s,s,s,s]",
    ),
    "mxfp6_e3m2": FormatInfo(
        name="mxfp6_e3m2", dt_code=5, scale_type="E8M0", c_dtype="fp32",
        k_elems=32, payload_bytes=32, scale_bytes=1, has_hif4_meta=False,
        conversion_note="u8_high6 [7:2] passthrough (low 2b masked to 0); 1B UE8M0 scale -> [s,s,s,s]",
    ),
    "mxfp6_e2m3": FormatInfo(
        name="mxfp6_e2m3", dt_code=6, scale_type="E8M0", c_dtype="fp32",
        k_elems=32, payload_bytes=32, scale_bytes=1, has_hif4_meta=False,
        conversion_note="u8_high6 [7:2] passthrough (low 2b masked to 0); 1B UE8M0 scale -> [s,s,s,s]",
    ),
    "mxfp4_e2m1": FormatInfo(
        name="mxfp4_e2m1", dt_code=7, scale_type="E8M0", c_dtype="fp32",
        k_elems=64, payload_bytes=32, scale_bytes=2, has_hif4_meta=False,
        conversion_note="u4x2[32] passthrough; 2B UE8M0 scale -> [s0,s0,s1,s1]",
    ),
    "nvfp4_e2m1": FormatInfo(
        name="nvfp4_e2m1", dt_code=8, scale_type="E4M3", c_dtype="fp32",
        k_elems=64, payload_bytes=32, scale_bytes=4, has_hif4_meta=False,
        conversion_note="u4x2[32] passthrough; 4B UE4M3 scale -> [s0,s1,s2,s3]",
    ),
    "hif4": FormatInfo(
        name="hif4", dt_code=9, scale_type="E6M2", c_dtype="fp32",
        k_elems=64, payload_bytes=32, scale_bytes=1, has_hif4_meta=True,
        conversion_note="u4x2[32] passthrough; 1B E6M2 -> [s,s,s,s]; e1(u16)/e2(u8) direct",
    ),
    "int8": FormatInfo(
        name="int8", dt_code=10, scale_type="NONE", c_dtype="int32",
        k_elems=32, payload_bytes=32, scale_bytes=0, has_hif4_meta=False,
        conversion_note="i8[32] passthrough; c_datatype=INT32",
    ),
}

FORMAT_ORDER: Tuple[str, ...] = tuple(SUPPORTED_FORMATS.keys())

UNSUPPORTED_FORMAT_REASONS: Dict[str, str] = {
    "uint8": "dp_top RTL only supports signed INT8 (DP_DT_INT8=10); UINT8 is not implemented in dp_top.",
}

# Built-in compute-ratio profiles: name -> (num_base, num_qe, num_q, num_e)
RATIO_PROFILES: Dict[str, Tuple[int, int, int, int]] = {
    "t8h16q32e64":  (4, 0, 0, 0),
    "e64":          (0, 0, 0, 4),
    "q32e64":       (0, 4, 0, 0),
    "q32":          (0, 0, 4, 0),
    "t8h16q32e96":  (4, 0, 0, 2),
    "t8h16q32e128": (4, 0, 0, 4),
    "t8h16q64e64":  (4, 0, 4, 0),
    "t8h16q96e64":  (4, 0, 8, 0),
    "t8h16q128e64": (4, 0, 12, 0),
    "t8h16q64e128": (4, 4, 0, 0),
    "t8h16q32e192": (4, 0, 0, 8),
    "t8h16q32e256": (4, 0, 0, 12),
    "t8h16q96e192": (4, 8, 0, 0),
    "t8h16q128e256": (4, 12, 0, 0),
}

PRIMARY_RATIO_PROFILES: Tuple[str, ...] = (
    "t8h16q32e64",
    "e64",
    "q32e64",
    "q32",
    "t8h16q32e96",
    "t8h16q64e64",
    "t8h16q64e128",
    "t8h16q32e256",
    "t8h16q128e256",
)


def profile_supported_formats(
    num_base: int,
    num_qe: int,
    num_q: int,
    num_e: int,
    enable_int8: Optional[int] = None,
) -> List[str]:
    """Return the ordered list of dataset formats legally supported by a dp_top ratio tuple."""
    allow_th = num_base > 0
    allow_int8 = (num_base > 0) and (enable_int8 != 0)
    allow_q = (num_base + num_qe + num_q) > 0
    allow_e = (num_base + num_qe + num_e) > 0
    out: List[str] = []
    for fmt in FORMAT_ORDER:
        dt = SUPPORTED_FORMATS[fmt].dt_code
        if dt <= 2 and allow_th:
            out.append(fmt)
        elif 3 <= dt <= 6 and allow_q:
            out.append(fmt)
        elif 7 <= dt <= 9 and allow_e:
            out.append(fmt)
        elif dt == 10 and allow_int8:
            out.append(fmt)
    return out


def profile_native_groups(
    fmt: str,
    num_base: int,
    num_qe: int,
    num_q: int,
    num_e: int,
) -> int:
    """Return the active hardware group count for format `fmt` on a given ratio tuple."""
    dt = SUPPORTED_FORMATS[fmt].dt_code
    if dt <= 2 or dt == 10:
        return num_base
    if 3 <= dt <= 6:
        return num_base + num_qe + num_q
    if 7 <= dt <= 9:
        return num_base + num_qe + num_e
    raise ValueError(f"Unknown dt_code {dt} for {fmt}")


def profile_native_k(
    fmt: str,
    num_base: int,
    num_qe: int,
    num_q: int,
    num_e: int,
) -> int:
    """Return the active logical K elements for format `fmt` on a given ratio tuple."""
    g = profile_native_groups(fmt, num_base, num_qe, num_q, num_e)
    epg = SUPPORTED_FORMATS[fmt].k_elems // 4
    return g * epg


def validate_dp_top_widths(local_w: int, global_w: int) -> Tuple[bool, str]:
    """Check dp_top.v RTL parameterization constraints for S3 (LOCAL_W) and S6 (GLOBAL_W).

    In dp_top.v:
      - LOCAL_W >= 24 (DP_MIN_LOCAL_W)
      - GROUP_MAG_W = LOCAL_W + 3, GLOBAL_MAG_W = GLOBAL_W - 1
      - With INT32 C bypassing directly into S7 3:2 CSA (SUM_W = GLOBAL_W + 3 >= 32),
        requires GLOBAL_MAG_W >= GROUP_MAG_W and GLOBAL_W >= 29 => GLOBAL_W >= max(LOCAL_W + 4, 29).
    """
    if local_w < 24:
        return False, f"LOCAL_W={local_w} < 24 (DP_MIN_LOCAL_W)"
    min_global = max(local_w + 4, 29)
    if global_w < min_global:
        return False, f"GLOBAL_W={global_w} < {min_global} (requires max(LOCAL_W+4, 29))"
    return True, ""


def load_dataset_manifest(dataset_dir: Path) -> Optional[dict]:
    manifest_path = dataset_dir / "manifest.json"
    if manifest_path.is_file():
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    return None


def discover_dataset_formats(
    dataset_dir: Path,
    requested: Optional[List[str]] = None,
) -> Tuple[List[str], Dict[str, str]]:
    """Return (selected_supported_formats, skipped_formats_with_reason)."""
    if not dataset_dir.is_dir():
        raise FileNotFoundError(f"Dataset directory does not exist: {dataset_dir}")

    available_dirs = {p.name for p in dataset_dir.iterdir() if p.is_dir()}
    skipped: Dict[str, str] = {}

    if requested is None or requested == ["all"]:
        selected: List[str] = []
        for fmt in FORMAT_ORDER:
            if fmt in available_dirs:
                selected.append(fmt)
            else:
                skipped[fmt] = "format directory not present in dataset"
        for extra in sorted(available_dirs - set(FORMAT_ORDER)):
            skipped[extra] = UNSUPPORTED_FORMAT_REASONS.get(
                extra, f"unsupported format for dp_top: {extra}"
            )
        return selected, skipped

    selected = []
    for fmt in requested:
        if fmt in UNSUPPORTED_FORMAT_REASONS:
            skipped[fmt] = UNSUPPORTED_FORMAT_REASONS[fmt]
            continue
        if fmt not in SUPPORTED_FORMATS:
            raise ValueError(
                f"Unknown format '{fmt}'. Supported dp_top formats: {', '.join(FORMAT_ORDER)}"
            )
        if fmt not in available_dirs:
            raise FileNotFoundError(f"Requested format directory missing: {dataset_dir / fmt}")
        selected.append(fmt)
    return selected, skipped


def validate_format_dir(fmt_dir: Path, fmt: str) -> Tuple[int, int]:
    """Validate required .bin files for an arbitrary-K format directory; return (n_cases, groups)."""
    info = SUPPORTED_FORMATS[fmt]
    c_path = fmt_dir / "c_init.bin"
    if not c_path.is_file():
        raise FileNotFoundError(f"Missing required file: {c_path}")
    c_size = c_path.stat().st_size
    if c_size == 0 or c_size % 4 != 0:
        raise ValueError(f"Invalid c_init.bin size ({c_size} bytes) in {fmt_dir}")
    n_cases = c_size // 4

    a_path = fmt_dir / "a_data.bin"
    if not a_path.is_file():
        raise FileNotFoundError(f"Missing required file for {fmt}: {a_path}")
    a_size = a_path.stat().st_size
    if a_size == 0 or a_size % (n_cases * 8) != 0:
        raise ValueError(f"Invalid a_data.bin size ({a_size} bytes for N={n_cases}) in {fmt_dir}")
    groups = a_size // (n_cases * 8)

    expected_sizes = {
        "a_data.bin": n_cases * groups * 8,
        "b_data.bin": n_cases * groups * 8,
    }
    if info.scale_bytes > 0:
        if info.dt_code == 8:  # nvfp4: 1 group/block
            gpb = 1
        elif info.dt_code == 7:  # mxfp4: 2 groups/block
            gpb = 2
        else:  # mxfp8/6, hif4: 4 groups/block
            gpb = 4
        sb = (groups + gpb - 1) // gpb
        expected_sizes["a_scale.bin"] = n_cases * sb
        expected_sizes["b_scale.bin"] = n_cases * sb
    if info.has_hif4_meta:
        e1_b = (groups * 4 + 7) // 8
        e2_b = (groups * 2 + 7) // 8
        expected_sizes["a_e1.bin"] = n_cases * e1_b
        expected_sizes["b_e1.bin"] = n_cases * e1_b
        expected_sizes["a_e2.bin"] = n_cases * e2_b
        expected_sizes["b_e2.bin"] = n_cases * e2_b

    for filename, exp_bytes in expected_sizes.items():
        fpath = fmt_dir / filename
        if not fpath.is_file():
            raise FileNotFoundError(f"Missing required file for {fmt}: {fpath}")
        actual = fpath.stat().st_size
        if actual != exp_bytes:
            raise ValueError(
                f"Size mismatch for {fpath}: expected {exp_bytes} bytes "
                f"(for N={n_cases}, G={groups}), got {actual} bytes"
            )
    return n_cases, groups


def validate_format_files(dataset_dir: Path, fmt: str) -> int:
    """Validate required .bin files and byte lengths for a 4-group format; return total case count N."""
    n_cases, _ = validate_format_dir(dataset_dir / fmt, fmt)
    return n_cases
