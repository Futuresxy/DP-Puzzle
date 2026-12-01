"""2D parameter sweep over S3 (LOCAL_W) and S6 (GLOBAL_W) using unified Hit@1ULP + Hit@4ULP."""
import csv
import json
from pathlib import Path
from typing import List, Optional, Tuple

from .builder import build_dp_top_harness
from .metrics import DEFAULT_HIT_TOL, judge_bucket
from .registry import validate_dp_top_widths
from .runner import run_evaluation


def run_width_sweep(
    *,
    dataset_dir: Path,
    output_dir: Path,
    local_widths: List[int],
    global_widths: List[int],
    formats: Optional[List[str]] = None,
    b200_dir: Optional[Path] = None,
    tol: float = DEFAULT_HIT_TOL,
    verilator_bin: Optional[str] = None,
    jobs: int = 4,
    keep_bins: bool = True,
) -> dict:
    """Sweep all valid (LOCAL_W, GLOBAL_W) pairs and emit CSV + JSON + Markdown summary."""
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    points: List[Tuple[int, int]] = []
    skipped_pairs: List[dict] = []
    for lw in local_widths:
        for gw in global_widths:
            ok, reason = validate_dp_top_widths(lw, gw)
            if ok:
                points.append((lw, gw))
            else:
                skipped_pairs.append({"local_w": lw, "global_w": gw, "reason": reason})

    if not points:
        raise ValueError("No valid (LOCAL_W, GLOBAL_W) pairs to sweep.")

    print(
        f"[dp_top_sweep] {len(points)} valid points (skipped {len(skipped_pairs)} invalid). "
        f"Criterion: Hit@1ULP & Hit@4ULP >= B200 - {tol*100:.1f}%. Output: {output_dir}",
        flush=True,
    )

    csv_rows: List[dict] = []
    point_summaries: List[dict] = []

    for idx, (lw, gw) in enumerate(points, 1):
        tag = f"L{lw}_G{gw}"
        pt_dir = output_dir / "points" / tag
        build = build_dp_top_harness(
            k_fp16=16,
            local_w=lw,
            global_w=gw,
            verilator_bin=verilator_bin,
            jobs=jobs,
        )
        run_sum = run_evaluation(
            build=build,
            dataset_dir=dataset_dir,
            output_dir=pt_dir,
            formats=formats,
            max_cases=0,
            eval_b200=True,
            b200_dir=b200_dir,
            tol=tol,
            quiet=True,
        )
        eval_json = json.loads((pt_dir / "eval_vs_b200.json").read_text(encoding="utf-8"))
        verdict = eval_json["verdict"]
        dut_res = eval_json["dut"]
        b200_res = eval_json["b200"]

        if not keep_bins:
            for bin_file in (pt_dir / "outputs").glob("*/dut_out.bin"):
                bin_file.unlink()

        min_d = verdict["min_delta_hit_1ulp"]
        min_d_s = f"{min_d*100:+.2f}%" if min_d is not None else "n/a"
        print(
            f"  [{idx:2d}/{len(points):2d}] {tag:<8}  sim={run_sum['total_sim_elapsed_sec']:4.2f}s  "
            f"PASS={verdict['pass_buckets']:2d}/{verdict['b200_compared_buckets']}  "
            f"min_Δ1ULP={min_d_s} ({verdict['worst_margin_bucket']})  "
            f"{'ALL_PASS' if verdict['fail_buckets'] == 0 else ', '.join(verdict['failed_buckets'])}",
            flush=True,
        )

        point_summaries.append({
            "tag": tag,
            "local_w": lw,
            "global_w": gw,
            "export_id": build.export_id,
            "sim_elapsed_sec": run_sum["total_sim_elapsed_sec"],
            "pass_buckets": verdict["pass_buckets"],
            "fail_buckets": verdict["fail_buckets"],
            "b200_compared_buckets": verdict["b200_compared_buckets"],
            "min_delta_hit_1ulp": min_d,
            "worst_margin_bucket": verdict["worst_margin_bucket"],
            "failed_buckets": verdict["failed_buckets"],
        })

        for fmt, buckets in dut_res.items():
            nv_b = b200_res.get(fmt, {})
            for cname, m in buckets.items():
                if m["kind"] == "int" and cname == "ALL":
                    continue
                nm = nv_b.get(cname)
                v = judge_bucket(m, nm, tol=tol)
                d1 = (m["hit_1ulp"] - nm["hit_1ulp"]) if (m["kind"] == "numeric" and nm) else ""
                d4 = (m["hit_4ulp"] - nm["hit_4ulp"]) if (m["kind"] == "numeric" and nm) else ""
                csv_rows.append({
                    "local_w": lw,
                    "global_w": gw,
                    "format": fmt,
                    "bucket": cname,
                    "kind": m["kind"],
                    "n": m["n"],
                    "verdict": v,
                    "dut_hit_1ulp": m.get("hit_1ulp", ""),
                    "b200_hit_1ulp": nm.get("hit_1ulp", "") if nm else "",
                    "delta_hit_1ulp": d1,
                    "dut_hit_4ulp": m.get("hit_4ulp", ""),
                    "b200_hit_4ulp": nm.get("hit_4ulp", "") if nm else "",
                    "delta_hit_4ulp": d4,
                    "dut_pass_rate": m.get("pass_rate", ""),
                    "b200_pass_rate": nm.get("pass_rate", "") if nm else "",
                })

    csv_path = output_dir / "sweep_matrix.csv"
    if csv_rows:
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(csv_rows[0].keys()))
            writer.writeheader()
            writer.writerows(csv_rows)

    md_lines = [
        "# `dp_top` S3 (`LOCAL_W`) × S6 (`GLOBAL_W`) 扫描汇总（统一 ULP 命中率标准）\n",
        f"- 全部 6 个数值桶统一通过标准：`DUT Hit@1ULP >= B200 - {tol*100:.1f}%` 且 `DUT Hit@4ULP >= B200 - {tol*100:.1f}%`\n",
        "| `LOCAL_W` (S3) | `GLOBAL_W` (S6) | B200-Tier Pass | 最小余量 `min Δ1ULP` (最紧桶) | Failed Buckets |",
        "| ---: | ---: | ---: | :--- | :--- |",
    ]
    for ps in point_summaries:
        fails = ", ".join(ps["failed_buckets"]) if ps["failed_buckets"] else "**NONE (ALL PASS)**"
        d1_s = f"{ps['min_delta_hit_1ulp']*100:+.2f}%" if ps["min_delta_hit_1ulp"] is not None else "n/a"
        md_lines.append(
            f"| {ps['local_w']} | {ps['global_w']} | "
            f"{ps['pass_buckets']}/{ps['b200_compared_buckets']} | "
            f"`{d1_s}` (`{ps['worst_margin_bucket']}`) | {fails} |"
        )
    md_path = output_dir / "sweep_report.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    sweep_summary = {
        "schema": "dp_top_sweep_v3",
        "dataset_dir": str(dataset_dir.resolve()),
        "tol": tol,
        "local_widths": local_widths,
        "global_widths": global_widths,
        "skipped_pairs": skipped_pairs,
        "points": point_summaries,
        "csv_path": str(csv_path),
        "report_md": str(md_path),
    }
    (output_dir / "sweep_summary.json").write_text(
        json.dumps(sweep_summary, indent=2) + "\n", encoding="utf-8"
    )
    print(f"[dp_top_sweep] DONE. Report: {md_path}  CSV: {csv_path}", flush=True)
    return sweep_summary
