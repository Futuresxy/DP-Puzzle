"""Execution engine for dp_top binary-dataset accuracy runs and B200 comparison."""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
from typing import Dict, List, Optional

from .builder import BuildArtifact, ROOT
from .metrics import DEFAULT_HIT_TOL, compare_vs_b200, evaluate_vs_mpfr_multik
from .registry import (
    DUT_OUT_FILENAME,
    FORMAT_ORDER,
    SUPPORTED_FORMATS,
    discover_dataset_formats,
    load_dataset_manifest,
    profile_native_groups,
    profile_native_k,
    profile_supported_formats,
    validate_format_dir,
)

DEFAULT_GOLDEN_DIR = ROOT / "test/testdata_arch/golden/dataset_v1"
DEFAULT_MULTIK_GOLDEN_DIR = ROOT / "test/testdata_arch/golden/dataset_power_multik_v1"
DEFAULT_B200_DIR = ROOT / "test/testdata_arch/ref_b200/dataset_v1"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_evaluation(
    *,
    build: BuildArtifact,
    dataset_dir: Path,
    output_dir: Path,
    formats: Optional[List[str]] = None,
    max_cases: int = 0,
    eval_b200: bool = True,
    golden_dir: Optional[Path] = None,
    b200_dir: Optional[Path] = None,
    tol: float = DEFAULT_HIT_TOL,
    command: Optional[List[str]] = None,
    quiet: bool = False,
) -> dict:
    """Run dp_top Verilator harness across selected formats and persist all raw dut_out.bin files."""
    started_utc = datetime.now(timezone.utc).isoformat()
    dataset_dir = dataset_dir.resolve()
    output_dir = output_dir.resolve()
    outputs_root = output_dir / "outputs"
    logs_root = output_dir / "logs"
    outputs_root.mkdir(parents=True, exist_ok=True)
    logs_root.mkdir(parents=True, exist_ok=True)

    if build.lint_log.is_file():
        shutil.copy2(build.lint_log, logs_root / "lint.log")
    if build.compile_log.is_file():
        shutil.copy2(build.compile_log, logs_root / "compile.log")

    manifest = load_dataset_manifest(dataset_dir)
    is_multik_dataset = bool(manifest and "datasets" in manifest)
    total_groups = (
        build.num_base_groups + build.num_qe_groups + build.num_q_groups + build.num_e_groups
    )
    allowed_by_profile = profile_supported_formats(
        build.num_base_groups,
        build.num_qe_groups,
        build.num_q_groups,
        build.num_e_groups,
        build.enable_int8,
    )
    allowed_set = set(allowed_by_profile)

    format_to_ds_key: Dict[str, str] = {}
    skipped: Dict[str, str] = {}

    if is_multik_dataset:
        req_fmts = FORMAT_ORDER if (formats is None or formats == ["all"]) else formats
        selected: List[str] = []
        for fmt in req_fmts:
            if fmt not in SUPPORTED_FORMATS:
                skipped[fmt] = f"unsupported format for dp_top: {fmt}"
                continue
            if fmt not in allowed_set:
                skipped[fmt] = (
                    f"format '{fmt}' is disabled by profile {build.profile_name} "
                    f"({build.num_base_groups},{build.num_qe_groups},{build.num_q_groups},{build.num_e_groups})."
                )
                continue
            nk = profile_native_k(
                fmt, build.num_base_groups, build.num_qe_groups, build.num_q_groups, build.num_e_groups
            )
            ds_key = f"{fmt}_K{nk}"
            if ds_key not in manifest["datasets"]:
                skipped[fmt] = f"native-K dataset '{ds_key}' not present in {dataset_dir}"
                continue
            selected.append(fmt)
            format_to_ds_key[fmt] = ds_key
    else:
        selected, skipped = discover_dataset_formats(dataset_dir, formats)
        filtered: List[str] = []
        for fmt in selected:
            if fmt in allowed_set:
                filtered.append(fmt)
                format_to_ds_key[fmt] = fmt
            else:
                skipped[fmt] = (
                    f"format '{fmt}' is disabled by profile {build.profile_name} "
                    f"({build.num_base_groups},{build.num_qe_groups},{build.num_q_groups},{build.num_e_groups})."
                )
        selected = filtered

    if not selected:
        raise RuntimeError(f"No supported dp_top formats selected/found in {dataset_dir}")

    if not quiet:
        print(
            f"[dp_top_eval] profile={build.profile_name} "
            f"({build.num_base_groups},{build.num_qe_groups},{build.num_q_groups},{build.num_e_groups})  "
            f"export={build.export_id}  LOCAL_W={build.local_w} GLOBAL_W={build.global_w}  "
            f"({'rebuilt' if build.rebuilt else 'cached'})",
            flush=True,
        )
        print(f"[dp_top_eval] dataset={dataset_dir}", flush=True)
        print(f"[dp_top_eval] output ={output_dir}", flush=True)
        for sfmt, reason in skipped.items():
            print(f"[dp_top_eval] SKIP {sfmt}: {reason}", flush=True)

    format_results: Dict[str, dict] = {}
    total_cases_run = 0
    total_elapsed = 0.0

    for fmt in selected:
        info = SUPPORTED_FORMATS[fmt]
        ds_key = format_to_ds_key[fmt]
        ds_subdir = (
            manifest["datasets"][ds_key].get("subdir", ds_key)
            if (is_multik_dataset and ds_key in manifest["datasets"])
            else ds_key
        )
        in_dir = dataset_dir / ds_subdir
        dataset_total, dataset_groups = validate_format_dir(in_dir, fmt)
        native_groups = profile_native_groups(
            fmt, build.num_base_groups, build.num_qe_groups, build.num_q_groups, build.num_e_groups
        )
        # Poison inactive extension slots whenever the dataset matches active groups < total_groups
        poison_inactive = (dataset_groups == native_groups) and (native_groups < total_groups)

        fmt_out_dir = outputs_root / fmt
        fmt_out_dir.mkdir(parents=True, exist_ok=True)
        out_bin = fmt_out_dir / DUT_OUT_FILENAME
        stats_json = fmt_out_dir / "run_info.json"
        sim_log = logs_root / f"sim_{fmt}.log"

        cmd = [
            str(build.exe_path),
            "--format", fmt,
            "--input-dir", str(in_dir),
            "--output-file", str(out_bin),
            "--stats-file", str(stats_json),
        ]
        if max_cases > 0:
            cmd += ["--max-cases", str(max_cases)]
        if poison_inactive:
            cmd += ["--poison-inactive"]

        proc = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
        sim_log.write_text(proc.stdout + proc.stderr, encoding="utf-8")
        if proc.returncode != 0:
            raise RuntimeError(
                f"Simulation failed for {fmt} (rc={proc.returncode}). "
                f"See {sim_log}\n{(proc.stdout + proc.stderr)[-2000:]}"
            )

        stats = json.loads(stats_json.read_text(encoding="utf-8"))
        out_sha256 = _sha256_file(out_bin)
        n_run = int(stats["n_cases"])
        elapsed = float(stats["elapsed_sec"])
        total_cases_run += n_run
        total_elapsed += elapsed

        run_info = {
            **stats,
            "dataset_key": ds_key,
            "dt_code": info.dt_code,
            "scale_type": info.scale_type,
            "out_dtype": info.c_dtype,
            "k_elems": dataset_groups * (info.k_elems // 4),
            "conversion": info.conversion_note,
            "input_dir": str(in_dir),
            "output_file": str(out_bin),
            "output_sha256": out_sha256,
            "dataset_total_cases": dataset_total,
        }
        stats_json.write_text(json.dumps(run_info, indent=2) + "\n", encoding="utf-8")
        format_results[fmt] = run_info

        if not quiet:
            speed_k = stats["cases_per_sec"] / 1000.0
            p_tag = " poison" if poison_inactive else ""
            print(
                f"  [{ds_key:<16}] PASS  G={dataset_groups:>2}/{total_groups:<2}{p_tag:<7} N={n_run:<6}  "
                f"{elapsed:5.2f}s ({speed_k:5.1f}k/s)  -> {DUT_OUT_FILENAME}",
                flush=True,
            )

    verdict_summary = None
    mpfr_summary = None
    if eval_b200 and max_cases == 0 and manifest is not None:
        dut_name = f"dp_top_{build.profile_name}_L{build.local_w}_G{build.global_w}"
        if is_multik_dataset:
            eff_golden = golden_dir or (
                DEFAULT_MULTIK_GOLDEN_DIR if dataset_dir.name == "dataset_power_multik_v1" else DEFAULT_GOLDEN_DIR
            )
            mpfr_summary = evaluate_vs_mpfr_multik(
                dataset_dir=dataset_dir,
                golden_dir=eff_golden,
                dut_outputs_dir=outputs_root,
                format_to_dataset_key=format_to_ds_key,
                dut_name=dut_name,
                out_md=output_dir / "eval_vs_mpfr.md",
                out_json=output_dir / "eval_vs_mpfr.json",
            )
            if not quiet:
                print(
                    f"[dp_top_eval] vs MPFR (native-K): int_exact={mpfr_summary['all_int_exact']}  "
                    f"special_pass={mpfr_summary['all_special_pass']}  "
                    f"min_power_Hit@1ULP={mpfr_summary['min_power_hit_1ulp']*100:.2f}% ({mpfr_summary['worst_power_format']})  "
                    f"min_normals_Hit@1ULP={mpfr_summary['min_normals_hit_1ulp']*100:.2f}%",
                    flush=True,
                )
        else:
            _, _, verdict_summary = compare_vs_b200(
                dataset_dir=dataset_dir,
                golden_dir=golden_dir or DEFAULT_GOLDEN_DIR,
                b200_dir=b200_dir or DEFAULT_B200_DIR,
                dut_outputs_dir=outputs_root,
                dut_name=dut_name,
                tol=tol,
                out_md=output_dir / "eval_vs_b200.md",
                out_json=output_dir / "eval_vs_b200.json",
            )
            if not quiet:
                min_d = verdict_summary["min_delta_hit_1ulp"]
                min_d_s = f"{min_d*100:+.2f}%" if min_d is not None else "n/a"
                print(
                    f"[dp_top_eval] vs B200 (Hit@1ULP & Hit@4ULP, tol={tol*100:.1f}%): "
                    f"{verdict_summary['pass_buckets']}/{verdict_summary['b200_compared_buckets']} PASS  "
                    f"min_Δ1ULP={min_d_s} ({verdict_summary['worst_margin_bucket']})",
                    flush=True,
                )

    finished_utc = datetime.now(timezone.utc).isoformat()
    run_meta = {
        "schema": "dp_top_eval_v3",
        "started_utc": started_utc,
        "finished_utc": finished_utc,
        "command": command or [],
        "rtl": {
            "top": "dp_top",
            "export_id": build.export_id,
            "export_dir": str(build.export_dir),
            "k_fp16": build.k_fp16,
            "local_w": build.local_w,
            "global_w": build.global_w,
        },
        "simulator": {
            "name": "verilator",
            "bin": build.verilator_bin,
            "version": build.verilator_version,
            "harness": "test/dp_top_eval/sim/dp_top_eval_main.cpp",
            "rebuilt": build.rebuilt,
        },
        "dataset": {
            "dir": str(dataset_dir),
            "version": manifest.get("version") if manifest else None,
            "seed": manifest.get("seed") if manifest else None,
            "max_cases": max_cases,
        },
        "output_dir": str(output_dir),
    }

    summary = {
        "schema": "dp_top_eval_summary_v3",
        "profile": build.profile_name,
        "ratio": {
            "num_base_groups": build.num_base_groups,
            "num_qe_groups": build.num_qe_groups,
            "num_q_groups": build.num_q_groups,
            "num_e_groups": build.num_e_groups,
            "enable_int8": build.enable_int8,
        },
        "export_id": build.export_id,
        "k_fp16": build.k_fp16,
        "local_w": build.local_w,
        "global_w": build.global_w,
        "formats_run": selected,
        "formats_skipped": skipped,
        "total_cases": total_cases_run,
        "total_sim_elapsed_sec": round(total_elapsed, 4),
        "all_protocol_pass": all(r["protocol_pass"] for r in format_results.values()),
        "b200_verdict": verdict_summary,
        "mpfr_verdict": mpfr_summary,
        "results": format_results,
    }

    (output_dir / "run_meta.json").write_text(json.dumps(run_meta, indent=2) + "\n", encoding="utf-8")
    (output_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    if not quiet:
        print(
            f"[dp_top_eval] DONE: {len(selected)} formats, {total_cases_run} cases in "
            f"{total_elapsed:.2f}s. Summary: {output_dir / 'summary.json'}",
            flush=True,
        )
    return summary
