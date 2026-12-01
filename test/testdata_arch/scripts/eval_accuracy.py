#!/usr/bin/env python3
"""
Decoupled Accuracy Evaluation & Bit-Width Sweep Comparator.

Modes:
  1. B200 Baseline Report (no --dut-dir):
       python3 eval_accuracy.py --out-md reports/b200_baseline.md
  2. DUT (RTL/CModel) vs B200 vs MPFR Golden:
       python3 eval_accuracy.py --dut-dir /path/to/dut_out --dut-name dp_w26 --out-md reports/dp_w26_vs_b200.md

Expected DUT output layout:
  <dut_dir>/<fmt>/dut_out.bin   (float32[N] for float formats, int32[N] for int8/uint8)
  (or configurable filename via --dut-filename, default: dut_out.bin)
"""

import argparse
import json
import math
from pathlib import Path
import numpy as np

BASE_DIR = Path("/home/songxy/workspace/DP-Puzzel/test/testdata_arch")
DATA_ROOT = BASE_DIR / "data/dataset_v1"
GOLDEN_ROOT = BASE_DIR / "golden/dataset_v1"
B200_ROOT = BASE_DIR / "ref_b200/dataset_v1"


def fp32_to_ordered_int(arr: np.ndarray) -> np.ndarray:
    """Map IEEE-754 float32 bits to monotonic int64 space so |a - b| = ULP distance."""
    u = np.asarray(arr, dtype=np.float32).view(np.uint32).astype(np.int64)
    return np.where((u & 0x80000000) != 0, 0x80000000 - u, u)


def compute_ulp_dist(actual: np.ndarray, ideal_fp32: np.ndarray) -> np.ndarray:
    a_ord = fp32_to_ordered_int(actual)
    r_ord = fp32_to_ordered_int(ideal_fp32)
    return np.abs(a_ord - r_ord)


def eval_float_bucket(
    actual: np.ndarray,
    g_fp64: np.ndarray,
    g_fp32: np.ndarray,
    g_abs_sum: np.ndarray,
    cat_name: str,
) -> dict:
    n = len(actual)
    if n == 0:
        return {"n": 0}

    if cat_name in ("zeros", "infinities", "nans"):
        # Rule-based special value check
        nan_a = np.isnan(actual)
        nan_g = np.isnan(g_fp32)
        inf_a = np.isinf(actual)
        inf_g = np.isinf(g_fp32)
        sign_match_inf = np.where(inf_g, inf_a & (np.signbit(actual) == np.signbit(g_fp32)), ~inf_a)
        # For finite values inside zeros/infinities/nans buckets (e.g. max-finite no-Inf formats),
        # check finite agreement via allclose
        fin_g = np.isfinite(g_fp32)
        fin_ok = np.where(
            fin_g,
            np.isfinite(actual) & (np.abs(actual.astype(np.float64) - g_fp64) <= 1e-5 + 1e-4 * np.abs(g_fp64)),
            True,
        )
        ok = np.where(nan_g, nan_a, np.where(inf_g, sign_match_inf, fin_ok))
        pass_cnt = int(np.sum(ok))
        return {
            "n": n,
            "kind": "special",
            "pass_cnt": pass_cnt,
            "pass_rate": pass_cnt / n,
            "nan_expected": int(np.sum(nan_g)),
            "nan_matched": int(np.sum(nan_g & nan_a)),
            "inf_expected": int(np.sum(inf_g)),
            "inf_matched": int(np.sum(inf_g & sign_match_inf)),
        }

    # Finite mask (exclude cases where exact result overflows FP32 to Inf or NaN)
    fin = np.isfinite(g_fp32) & np.isfinite(actual)
    n_fin = int(np.sum(fin))
    special_mismatch = int(np.sum((np.isnan(g_fp32) != np.isnan(actual)) | (np.isinf(g_fp32) != np.isinf(actual))))
    if n_fin == 0:
        return {"n": n, "kind": "numeric", "n_fin": 0, "special_mismatch": special_mismatch}

    a64 = actual[fin].astype(np.float64)
    r64 = g_fp64[fin]
    r32 = g_fp32[fin]
    abs_sum = g_abs_sum[fin]

    diff = a64 - r64
    abs_diff = np.abs(diff)
    norm_r = float(np.linalg.norm(r64))
    norm_e = float(np.linalg.norm(diff))
    rel_l2 = (norm_e / norm_r) if norm_r > 0 else (0.0 if norm_e == 0 else float("inf"))
    sqnr_db = (-20.0 * math.log10(rel_l2)) if (rel_l2 > 0 and math.isfinite(rel_l2)) else (999.0 if rel_l2 == 0 else -999.0)

    norm_a = float(np.linalg.norm(a64))
    cos_sim = float(np.dot(a64, r64) / (norm_a * norm_r)) if (norm_a > 0 and norm_r > 0) else 1.0

    # PyTorch-style AllClose (rtol=1e-5, atol=1e-6 for FP32 output)
    allclose_ok = abs_diff <= (1e-6 + 1e-5 * np.abs(r64))
    allclose_rate = float(np.mean(allclose_ok))

    # ULP distance against exact-then-RNE FP32
    ulps = compute_ulp_dist(actual[fin], r32)
    mean_ulp = float(np.mean(ulps))
    p999_ulp = float(np.percentile(ulps, 99.9))
    max_ulp = int(np.max(ulps))

    # Condition-number normalized backward error eta = |y - s_exact| / (sum|a*b| + |c|)
    valid_den = abs_sum > 0
    if np.any(valid_den):
        eta = abs_diff[valid_den] / abs_sum[valid_den]
        eta_p999 = float(np.percentile(eta, 99.9))
        eta_max = float(np.max(eta))
        eff_bits = (-math.log2(eta_p999)) if eta_p999 > 0 else 64.0
    else:
        eta_p999, eta_max, eff_bits = 0.0, 0.0, 64.0

    return {
        "n": n,
        "kind": "numeric",
        "n_fin": n_fin,
        "special_mismatch": special_mismatch,
        "rel_l2": rel_l2,
        "sqnr_db": sqnr_db,
        "cos_sim": cos_sim,
        "allclose_rate": allclose_rate,
        "mean_ulp": mean_ulp,
        "p999_ulp": p999_ulp,
        "max_ulp": max_ulp,
        "eta_p999": eta_p999,
        "eta_max": eta_max,
        "eff_bits_p999": eff_bits,
        "max_ae": float(np.max(abs_diff)),
    }


def eval_int_bucket(actual: np.ndarray, golden: np.ndarray) -> dict:
    diff = np.abs(actual.astype(np.int64) - golden.astype(np.int64))
    return {
        "n": int(len(actual)),
        "kind": "int",
        "mismatch": int(np.sum(diff != 0)),
        "max_ae": int(np.max(diff)) if len(diff) else 0,
    }


def evaluate_backend(manifest: dict, backend_dir: Path, filename: str) -> dict:
    results = {}
    cats = manifest["categories"]
    for fmt, info in manifest["formats"].items():
        out_path = backend_dir / fmt / filename
        if not out_path.exists():
            continue
        cat_ids = np.fromfile(DATA_ROOT / fmt / "category_id.bin", dtype=np.uint8)
        fmt_res = {}
        if info["out_dtype"] == "int32":
            act = np.fromfile(out_path, dtype=np.int32)
            gld = np.fromfile(GOLDEN_ROOT / fmt / "golden_int32.bin", dtype=np.int32)
            for cid, cname in enumerate(cats):
                m = (cat_ids == cid)
                if np.any(m):
                    fmt_res[cname] = eval_int_bucket(act[m], gld[m])
            fmt_res["ALL"] = eval_int_bucket(act, gld)
        else:
            act = np.fromfile(out_path, dtype=np.float32)
            g64 = np.fromfile(GOLDEN_ROOT / fmt / "golden_fp64.bin", dtype=np.float64)
            g32 = np.fromfile(GOLDEN_ROOT / fmt / "golden_rne_fp32.bin", dtype=np.float32)
            gabs = np.fromfile(GOLDEN_ROOT / fmt / "golden_abs_sum_fp64.bin", dtype=np.float64)
            for cid, cname in enumerate(cats):
                m = (cat_ids == cid)
                if np.any(m):
                    fmt_res[cname] = eval_float_bucket(act[m], g64[m], g32[m], gabs[m], cname)
        results[fmt] = fmt_res
    return results


def judge_same_tier(dut_m: dict, nv_m: dict, cat_name: str, alpha: float = 1.25) -> str:
    if nv_m is None:
        return "NO_NV_REF"
    if dut_m["kind"] == "int":
        return "PASS" if dut_m["mismatch"] == 0 else "FAIL"
    if dut_m["kind"] == "special":
        return "PASS" if dut_m["pass_rate"] >= nv_m["pass_rate"] - 1e-9 else "FAIL"
    if cat_name in ("cancel", "swamping", "wide_scale"):
        nv_eta = max(nv_m["eta_p999"], 1e-12)
        ok = dut_m["eta_p999"] <= alpha * nv_eta + 1e-9
        return "PASS" if ok else "FAIL"
    else:
        nv_rel = max(nv_m["rel_l2"], 1e-12)
        ok_rel = dut_m["rel_l2"] <= alpha * nv_rel + 1e-8
        ok_ulp = dut_m["p999_ulp"] <= max(math.ceil(alpha * nv_m["p999_ulp"]), nv_m["p999_ulp"] + 1)
        ok_ac = dut_m["allclose_rate"] >= nv_m["allclose_rate"] - 0.001
        return "PASS" if (ok_rel and ok_ulp and ok_ac) else "FAIL"


def format_markdown(b200_res: dict, dut_res: dict | None, dut_name: str) -> str:
    lines = ["# DP Accuracy Evaluation Report\n"]
    if dut_res is None:
        lines.append("## NVIDIA B200 Tensor Core Baseline (vs 256-bit MPFR Golden)\n")
        for fmt, buckets in b200_res.items():
            lines.append(f"### `{fmt}`")
            sample = next(iter(buckets.values()))
            if sample["kind"] == "int":
                lines.append("| Bucket | N | Mismatch | MaxAE |")
                lines.append("| :--- | ---: | ---: | ---: |")
                for cname, m in buckets.items():
                    lines.append(f"| `{cname}` | {m['n']} | {m['mismatch']} | {m['max_ae']} |")
            else:
                lines.append("| Bucket | N | PassRate / AllClose | Rel-L2 | SQNR (dB) | CosSim | P99.9 ULP | EffBits(η P99.9) |")
                lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
                for cname, m in buckets.items():
                    if m["kind"] == "special":
                        lines.append(f"| `{cname}` | {m['n']} | **{m['pass_rate']*100:.2f}%** (special) | - | - | - | - | - |")
                    else:
                        lines.append(
                            f"| `{cname}` | {m['n_fin']}/{m['n']} | {m['allclose_rate']*100:.2f}% | "
                            f"{m['rel_l2']:.2e} | {m['sqnr_db']:.2f} | {m['cos_sim']:.6f} | "
                            f"{m['p999_ulp']:.1f} | {m['eff_bits_p999']:.2f}b |"
                        )
            lines.append("")
    else:
        lines.append(f"## `{dut_name}` vs NVIDIA B200 (against 256-bit MPFR Golden)\n")
        for fmt, buckets in dut_res.items():
            nv_b = b200_res.get(fmt, {})
            lines.append(f"### `{fmt}`")
            sample = next(iter(buckets.values()))
            if sample["kind"] == "int":
                lines.append("| Bucket | N | DUT Mismatch | B200 Mismatch | Verdict |")
                lines.append("| :--- | ---: | ---: | ---: | :--- |")
                for cname, m in buckets.items():
                    nm = nv_b.get(cname)
                    v = judge_same_tier(m, nm, cname)
                    nv_mm = nm["mismatch"] if nm else "-"
                    lines.append(f"| `{cname}` | {m['n']} | {m['mismatch']} | {nv_mm} | **{v}** |")
            else:
                lines.append("| Bucket | DUT Rel-L2 | B200 Rel-L2 | DUT P99.9 ULP | B200 P99.9 ULP | DUT EffBits | B200 EffBits | Verdict |")
                lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |")
                for cname, m in buckets.items():
                    nm = nv_b.get(cname)
                    v = judge_same_tier(m, nm, cname)
                    if m["kind"] == "special":
                        nv_pr = f"{nm['pass_rate']*100:.2f}%" if nm else "-"
                        lines.append(f"| `{cname}` | {m['pass_rate']*100:.2f}% (spec) | {nv_pr} | - | - | - | - | **{v}** |")
                    else:
                        nv_rel = f"{nm['rel_l2']:.2e}" if nm else "-"
                        nv_ulp = f"{nm['p999_ulp']:.1f}" if nm else "-"
                        nv_eb = f"{nm['eff_bits_p999']:.2f}b" if nm else "-"
                        lines.append(
                            f"| `{cname}` | {m['rel_l2']:.2e} | {nv_rel} | {m['p999_ulp']:.1f} | {nv_ulp} | "
                            f"{m['eff_bits_p999']:.2f}b | {nv_eb} | **{v}** |"
                        )
            lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--b200-dir", type=Path, default=B200_ROOT)
    ap.add_argument("--dut-dir", type=Path, default=None)
    ap.add_argument("--dut-name", type=str, default="ours_dp")
    ap.add_argument("--dut-filename", type=str, default="dut_out.bin")
    ap.add_argument("--out-md", type=Path, default=None)
    ap.add_argument("--out-json", type=Path, default=None)
    args = ap.parse_args()

    manifest = json.loads((DATA_ROOT / "manifest.json").read_text())
    b200_res = evaluate_backend(manifest, args.b200_dir, "b200_out.bin")
    dut_res = evaluate_backend(manifest, args.dut_dir, args.dut_filename) if args.dut_dir else None

    md = format_markdown(b200_res, dut_res, args.dut_name)
    if args.out_md:
        args.out_md.parent.mkdir(parents=True, exist_ok=True)
        args.out_md.write_text(md)
        print(f"[eval] Wrote markdown report to {args.out_md}")
    else:
        print(md)
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps({"b200": b200_res, "dut": dut_res}, indent=2))
        print(f"[eval] Wrote JSON metrics to {args.out_json}")


if __name__ == "__main__":
    main()
