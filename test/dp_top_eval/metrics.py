"""Unified, concise ULP-based accuracy evaluation for dp_top vs NVIDIA B200 against MPFR Golden.

Unified Pass Criteria (all against the MPFR mathematical golden):
  1. Integer (int8):
       mismatch == 0
  2. Special values (zeros, infinities, nans):
       DUT PassRate >= B200 PassRate
  3. All 6 numeric buckets (normals, subnormals, real_qwen3_8b, cancel, swamping, wide_scale):
       DUT Hit@1ULP >= B200 Hit@1ULP - tol   (default tol = 0.001, i.e. 0.1%)
       DUT Hit@4ULP >= B200 Hit@4ULP - tol   (default tol = 0.001, i.e. 0.1%)
"""
from pathlib import Path
import json
from typing import Dict, List, Optional, Tuple

import numpy as np

from .registry import DUT_OUT_FILENAME, load_dataset_manifest

SPECIAL_BUCKETS = ("zeros", "infinities", "nans")
DEFAULT_HIT_TOL = 0.001  # 0.1%


def _fp32_to_ordered_int(arr: np.ndarray) -> np.ndarray:
    u = np.asarray(arr, dtype=np.float32).view(np.uint32).astype(np.int64)
    # Treat +0.0 and -0.0 as equal (0 ULP apart)
    u = np.where((u & 0x7FFFFFFF) == 0, np.int64(0), u)
    return np.where((u & 0x80000000) != 0, 0x80000000 - u, u)


def eval_int_bucket(actual: np.ndarray, golden: np.ndarray) -> dict:
    diff = np.abs(actual.astype(np.int64) - golden.astype(np.int64))
    return {
        "kind": "int",
        "n": int(len(actual)),
        "mismatch": int(np.sum(diff != 0)),
        "max_ae": int(np.max(diff)) if len(diff) else 0,
    }


def eval_special_bucket(actual: np.ndarray, g_fp64: np.ndarray, g_fp32: np.ndarray) -> dict:
    n = len(actual)
    nan_a = np.isnan(actual)
    nan_g = np.isnan(g_fp32)
    inf_a = np.isinf(actual)
    inf_g = np.isinf(g_fp32)
    sign_match_inf = np.where(inf_g, inf_a & (np.signbit(actual) == np.signbit(g_fp32)), ~inf_a)
    fin_g = np.isfinite(g_fp32)
    with np.errstate(invalid="ignore"):
        fin_ok = np.where(
            fin_g,
            np.isfinite(actual) & (np.abs(actual.astype(np.float64) - g_fp64) <= 1e-5 + 1e-4 * np.abs(g_fp64)),
            True,
        )
    ok = np.where(nan_g, nan_a, np.where(inf_g, sign_match_inf, fin_ok))
    pass_cnt = int(np.sum(ok))
    return {
        "kind": "special",
        "n": int(n),
        "pass_cnt": pass_cnt,
        "pass_rate": pass_cnt / n if n else 1.0,
    }


def eval_numeric_bucket(actual: np.ndarray, g_fp32: np.ndarray) -> dict:
    n = len(actual)
    fin = np.isfinite(g_fp32) & np.isfinite(actual)
    n_fin = int(np.sum(fin))
    special_mis = int(
        np.sum((np.isnan(g_fp32) != np.isnan(actual)) | (np.isinf(g_fp32) != np.isinf(actual)))
    )
    if n_fin == 0:
        return {
            "kind": "numeric",
            "n": int(n),
            "n_fin": 0,
            "special_mismatch": special_mis,
            "hit_0ulp": 0.0,
            "hit_1ulp": 0.0,
            "hit_4ulp": 0.0,
        }

    ulps = np.abs(_fp32_to_ordered_int(actual[fin]) - _fp32_to_ordered_int(g_fp32[fin]))
    return {
        "kind": "numeric",
        "n": int(n),
        "n_fin": n_fin,
        "special_mismatch": special_mis,
        "hit_0ulp": float(np.mean(ulps == 0)),
        "hit_1ulp": float(np.mean(ulps <= 1)),
        "hit_4ulp": float(np.mean(ulps <= 4)),
    }


def evaluate_backend(
    dataset_dir: Path,
    golden_dir: Path,
    backend_dir: Path,
    filename: str,
) -> Dict[str, Dict[str, dict]]:
    manifest = load_dataset_manifest(dataset_dir)
    if manifest is None:
        raise FileNotFoundError(f"Missing manifest.json in {dataset_dir}")

    cats = manifest["categories"]
    results: Dict[str, Dict[str, dict]] = {}
    for fmt, info in manifest["formats"].items():
        out_path = backend_dir / fmt / filename
        if not out_path.is_file():
            continue
        cat_ids = np.fromfile(dataset_dir / fmt / "category_id.bin", dtype=np.uint8)
        fmt_res: Dict[str, dict] = {}
        if info["out_dtype"] == "int32":
            act = np.fromfile(out_path, dtype=np.int32)
            gld = np.fromfile(golden_dir / fmt / "golden_int32.bin", dtype=np.int32)
            for cid, cname in enumerate(cats):
                m = cat_ids == cid
                if np.any(m):
                    fmt_res[cname] = eval_int_bucket(act[m], gld[m])
            fmt_res["ALL"] = eval_int_bucket(act, gld)
        else:
            act = np.fromfile(out_path, dtype=np.float32)
            g64 = np.fromfile(golden_dir / fmt / "golden_fp64.bin", dtype=np.float64)
            g32 = np.fromfile(golden_dir / fmt / "golden_rne_fp32.bin", dtype=np.float32)
            for cid, cname in enumerate(cats):
                m = cat_ids == cid
                if not np.any(m):
                    continue
                if cname in SPECIAL_BUCKETS:
                    fmt_res[cname] = eval_special_bucket(act[m], g64[m], g32[m])
                else:
                    fmt_res[cname] = eval_numeric_bucket(act[m], g32[m])
        results[fmt] = fmt_res
    return results


def judge_bucket(dut_m: dict, b200_m: Optional[dict], tol: float = DEFAULT_HIT_TOL) -> str:
    if b200_m is None:
        return "NO_B200_REF"
    kind = dut_m["kind"]
    if kind == "int":
        return "PASS" if dut_m["mismatch"] == 0 else "FAIL"
    if kind == "special":
        return "PASS" if dut_m["pass_rate"] >= b200_m["pass_rate"] - 1e-9 else "FAIL"
    ok_1 = dut_m["hit_1ulp"] >= b200_m["hit_1ulp"] - tol
    ok_4 = dut_m["hit_4ulp"] >= b200_m["hit_4ulp"] - tol
    return "PASS" if (ok_1 and ok_4) else "FAIL"


def compare_vs_b200(
    *,
    dataset_dir: Path,
    golden_dir: Path,
    b200_dir: Path,
    dut_outputs_dir: Path,
    dut_name: str,
    tol: float = DEFAULT_HIT_TOL,
    out_md: Optional[Path] = None,
    out_json: Optional[Path] = None,
) -> Tuple[dict, dict, dict]:
    """Compare DUT vs B200 using the unified Hit@1ULP + Hit@4ULP standard."""
    b200_res = evaluate_backend(dataset_dir, golden_dir, b200_dir, "b200_out.bin")
    dut_res = evaluate_backend(dataset_dir, golden_dir, dut_outputs_dir, DUT_OUT_FILENAME)

    pass_cnt = 0
    fail_cnt = 0
    no_ref_cnt = 0
    failed_buckets: List[str] = []
    min_delta_1ulp: Optional[float] = None
    worst_bucket: Optional[str] = None

    for fmt, buckets in dut_res.items():
        nv_b = b200_res.get(fmt, {})
        for cname, m in buckets.items():
            if m["kind"] == "int" and cname == "ALL":
                continue
            nm = nv_b.get(cname)
            v = judge_bucket(m, nm, tol=tol)
            if v == "PASS":
                pass_cnt += 1
            elif v == "FAIL":
                fail_cnt += 1
                failed_buckets.append(f"{fmt}/{cname}")
            else:
                no_ref_cnt += 1
            if m["kind"] == "numeric" and nm is not None:
                d1 = m["hit_1ulp"] - nm["hit_1ulp"]
                if min_delta_1ulp is None or d1 < min_delta_1ulp:
                    min_delta_1ulp = d1
                    worst_bucket = f"{fmt}/{cname}"

    verdict = {
        "standard": f"unified_ulp_hit_v1 (tol={tol*100:.2f}%)",
        "dut_name": dut_name,
        "b200_compared_buckets": pass_cnt + fail_cnt,
        "pass_buckets": pass_cnt,
        "fail_buckets": fail_cnt,
        "no_b200_ref_buckets": no_ref_cnt,
        "failed_buckets": failed_buckets,
        "min_delta_hit_1ulp": round(min_delta_1ulp, 6) if min_delta_1ulp is not None else None,
        "worst_margin_bucket": worst_bucket,
    }

    if out_md is not None:
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(format_markdown(b200_res, dut_res, dut_name, tol), encoding="utf-8")
    if out_json is not None:
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(
            json.dumps({"verdict": verdict, "b200": b200_res, "dut": dut_res}, indent=2) + "\n",
            encoding="utf-8",
        )
    return dut_res, b200_res, verdict


def format_markdown(
    b200_res: dict,
    dut_res: dict,
    dut_name: str,
    tol: float = DEFAULT_HIT_TOL,
) -> str:
    lines = [
        f"# `{dut_name}` vs NVIDIA B200 精度对比报告（统一 ULP 命中率标准）\n",
        "- **整数**：`mismatch == 0`",
        "- **特殊值**（`zeros`/`infinities`/`nans`）：`DUT PassRate >= B200 PassRate`",
        f"- **全部 6 个数值桶**（`real_qwen3_8b`/`normals`/`subnormals`/`cancel`/`swamping`/`wide_scale`）："
        f"`DUT Hit@1ULP >= B200 - {tol*100:.1f}%` 且 `DUT Hit@4ULP >= B200 - {tol*100:.1f}%`\n",
    ]
    for fmt, buckets in dut_res.items():
        nv_b = b200_res.get(fmt, {})
        lines.append(f"## `{fmt}`")
        sample = next(iter(buckets.values()))
        if sample["kind"] == "int":
            lines.append("| Bucket | N | DUT Mismatch | B200 Mismatch | Verdict |")
            lines.append("| :--- | ---: | ---: | ---: | :--- |")
            for cname, m in buckets.items():
                nm = nv_b.get(cname)
                v = judge_bucket(m, nm, tol)
                nv_mm = nm["mismatch"] if nm else "-"
                lines.append(f"| `{cname}` | {m['n']} | {m['mismatch']} | {nv_mm} | **{v}** |")
        else:
            lines.append("| Bucket | DUT BitAcc (0ULP) | B200 BitAcc (0ULP) | DUT Hit@1ULP | B200 Hit@1ULP | Δ1ULP | DUT Hit@4ULP | B200 Hit@4ULP | Verdict |")
            lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |")
            for cname, m in buckets.items():
                nm = nv_b.get(cname)
                v = judge_bucket(m, nm, tol)
                if m["kind"] == "special":
                    nv_pr = f"{nm['pass_rate']*100:.2f}%" if nm else "-"
                    lines.append(
                        f"| `{cname}` | - | - | {m['pass_rate']*100:.2f}% (spec) | {nv_pr} | - | - | - | **{v}** |"
                    )
                else:
                    if nm is not None:
                        d1 = (m["hit_1ulp"] - nm["hit_1ulp"]) * 100.0
                        d1_s = f"{d1:+.2f}%"
                        nv_h0 = f"{nm['hit_0ulp']*100:.2f}%"
                        nv_h1 = f"{nm['hit_1ulp']*100:.2f}%"
                        nv_h4 = f"{nm['hit_4ulp']*100:.2f}%"
                    else:
                        d1_s, nv_h0, nv_h1, nv_h4 = "-", "-", "-", "-"
                    lines.append(
                        f"| `{cname}` | {m['hit_0ulp']*100:.2f}% | {nv_h0} | "
                        f"{m['hit_1ulp']*100:.2f}% | {nv_h1} | {d1_s} | "
                        f"{m['hit_4ulp']*100:.2f}% | {nv_h4} | **{v}** |"
                    )
        lines.append("")
    return "\n".join(lines)


def evaluate_vs_mpfr_multik(
    *,
    dataset_dir: Path,
    golden_dir: Path,
    dut_outputs_dir: Path,
    format_to_dataset_key: Dict[str, str],
    dut_name: str,
    out_md: Optional[Path] = None,
    out_json: Optional[Path] = None,
) -> dict:
    """Evaluate native-K DUT outputs against the MPFR golden for dataset_power_multik_v1."""
    manifest = load_dataset_manifest(dataset_dir)
    if manifest is None:
        raise FileNotFoundError(f"Missing manifest.json in {dataset_dir}")
    cats = manifest["categories"]

    per_format: Dict[str, dict] = {}
    all_special_pass = True
    all_int_exact = True
    min_power_hit1 = 1.0
    min_normals_hit1 = 1.0
    worst_power_fmt = ""

    md_lines = [
        f"# {dut_name} Native-K Multi-Ratio MPFR Verification",
        "",
        "| Format | Dataset | Power BitAcc (0ULP) | Power Hit@1ULP | Power Hit@4ULP | Normals BitAcc (0ULP) | Normals Hit@1ULP | Zeros (Exact Sign) | Inf/NaN Pass | SpecMis |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    for fmt, ds_key in format_to_dataset_key.items():
        out_path = dut_outputs_dir / fmt / DUT_OUT_FILENAME
        if not out_path.is_file():
            continue
        ds_meta = manifest["datasets"][ds_key]
        ds_subdir = ds_meta.get("subdir", ds_key)
        in_dir = dataset_dir / ds_subdir
        g_dir = golden_dir / ds_subdir
        cat_ids = np.fromfile(in_dir / "category_id.bin", dtype=np.uint8)

        buckets: Dict[str, dict] = {}
        if ds_meta["out_dtype"] == "int32":
            actual = np.fromfile(out_path, dtype=np.int32)
            golden = np.fromfile(g_dir / "golden_int32.bin", dtype=np.int32)
            n = min(len(actual), len(golden))
            actual, golden, cat_ids = actual[:n], golden[:n], cat_ids[:n]
            total_mm = int(np.sum(actual != golden))
            if total_mm != 0:
                all_int_exact = False
            for cid, cname in enumerate(cats):
                mask = cat_ids == cid
                if np.any(mask):
                    buckets[cname] = eval_int_bucket(actual[mask], golden[mask])
            per_format[fmt] = {"dataset_key": ds_key, "k": ds_meta["k"], "groups": ds_meta["groups"], "buckets": buckets}
            md_lines.append(
                f"| `{fmt}` | `{ds_key}` | {'100.00%' if total_mm == 0 else 'FAIL'} (mm={total_mm}) | 100.00% | 100.00% | 100.00% | 100.00% | 100.00% | - | 0 |"
            )
            continue

        actual = np.fromfile(out_path, dtype=np.float32)
        g_fp64 = np.fromfile(g_dir / "golden_fp64.bin", dtype=np.float64)
        g_fp32 = np.fromfile(g_dir / "golden_rne_fp32.bin", dtype=np.float32)
        n = min(len(actual), len(g_fp32))
        actual, g_fp64, g_fp32, cat_ids = actual[:n], g_fp64[:n], g_fp32[:n], cat_ids[:n]

        spec_mis_total = 0
        for cid, cname in enumerate(cats):
            mask = cat_ids == cid
            if not np.any(mask):
                continue
            if cname == "zeros":
                # Strict signed-zero bit match (verifies &negative_zero across all N sources)
                a_u32 = actual[mask].view(np.uint32)
                g_u32 = g_fp32[mask].view(np.uint32)
                exact_ok = int(np.sum(a_u32 == g_u32))
                cnt = int(len(a_u32))
                if exact_ok != cnt:
                    all_special_pass = False
                buckets[cname] = {
                    "kind": "special_signed_zero",
                    "n": cnt,
                    "pass_cnt": exact_ok,
                    "pass_rate": exact_ok / cnt if cnt else 1.0,
                }
            elif cname in ("infinities", "nans"):
                m = eval_special_bucket(actual[mask], g_fp64[mask], g_fp32[mask])
                if m["pass_cnt"] != m["n"]:
                    all_special_pass = False
                buckets[cname] = m
            else:
                m = eval_numeric_bucket(actual[mask], g_fp32[mask])
                # Also record max_ulp for diagnostics
                fin = np.isfinite(g_fp32[mask]) & np.isfinite(actual[mask])
                if np.any(fin):
                    ulps = np.abs(_fp32_to_ordered_int(actual[mask][fin]) - _fp32_to_ordered_int(g_fp32[mask][fin]))
                    m["max_ulp"] = int(np.max(ulps))
                else:
                    m["max_ulp"] = 0
                spec_mis_total += int(m["special_mismatch"])
                buckets[cname] = m

        pwr = buckets.get("real_qwen3_8b", {})
        nrm = buckets.get("normals", {})
        zro = buckets.get("zeros", {})
        inf_m = buckets.get("infinities", {})
        nan_m = buckets.get("nans", {})
        p_h0 = pwr.get("hit_0ulp", 1.0)
        p_h1 = pwr.get("hit_1ulp", 1.0)
        p_h4 = pwr.get("hit_4ulp", 1.0)
        n_h0 = nrm.get("hit_0ulp", 1.0)
        n_h1 = nrm.get("hit_1ulp", 1.0)
        if p_h1 < min_power_hit1:
            min_power_hit1 = p_h1
            worst_power_fmt = f"{fmt}({ds_key})"
        if n_h1 < min_normals_hit1:
            min_normals_hit1 = n_h1

        inf_nan_ok = inf_m.get("pass_cnt", 0) + nan_m.get("pass_cnt", 0)
        inf_nan_tot = inf_m.get("n", 0) + nan_m.get("n", 0)
        inf_nan_rate = (inf_nan_ok / inf_nan_tot) if inf_nan_tot else 1.0

        md_lines.append(
            f"| `{fmt}` | `{ds_key}` | {p_h0*100:.2f}% | {p_h1*100:.2f}% | {p_h4*100:.2f}% "
            f"| {n_h0*100:.2f}% | {n_h1*100:.2f}% | {zro.get('pass_rate', 1.0)*100:.2f}% | {inf_nan_rate*100:.2f}% | {spec_mis_total} |"
        )
        per_format[fmt] = {
            "dataset_key": ds_key,
            "k": ds_meta["k"],
            "groups": ds_meta["groups"],
            "buckets": buckets,
        }

    summary = {
        "dut_name": dut_name,
        "all_int_exact": all_int_exact,
        "all_special_pass": all_special_pass,
        "min_power_hit_1ulp": min_power_hit1,
        "worst_power_format": worst_power_fmt,
        "min_normals_hit_1ulp": min_normals_hit1,
        "formats": per_format,
    }
    if out_json is not None:
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    if out_md is not None:
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return summary
