#!/usr/bin/env python3
"""Unified CLI for dp_top Verilator accuracy evaluation and S3/S6 width sweeping.

Subcommands:
  list    Show supported dp_top formats and raw .bin -> dp_top conversion rules
  run     Run dp_top on a binary dataset, save dut_out.bin, and compare vs B200
  sweep   Sweep S3 (LOCAL_W) x S6 (GLOBAL_W) and generate CSV/JSON/MD reports
"""
from datetime import datetime, timezone
from pathlib import Path
import argparse
import sys

TEST_DIR = Path(__file__).resolve().parent
ROOT = TEST_DIR.parent
sys.path.insert(0, str(TEST_DIR))

from dp_top_eval.builder import build_dp_top_harness  # noqa: E402
from dp_top_eval.registry import (  # noqa: E402
    DUT_OUT_FILENAME,
    FORMAT_ORDER,
    SUPPORTED_FORMATS,
    UNSUPPORTED_FORMAT_REASONS,
    validate_dp_top_widths,
)
from dp_top_eval.runner import run_evaluation  # noqa: E402
from dp_top_eval.sweep import run_width_sweep  # noqa: E402

DEFAULT_DATASET_DIR = ROOT / "test/testdata_arch/data/dataset_v1"
DEFAULT_RUNS_ROOT = ROOT / "test/runs/dp_top_eval"


def _parse_int_list(raw: str) -> list[int]:
    return [int(x.strip()) for x in raw.split(",") if x.strip()]


def _parse_formats(raw: str) -> list[str]:
    fmts = [f.strip() for f in raw.split(",") if f.strip()]
    return fmts or ["all"]


def _cmd_list(_args) -> int:
    print("Supported dp_top formats (output filename: " + DUT_OUT_FILENAME + "):")
    for fmt in FORMAT_ORDER:
        info = SUPPORTED_FORMATS[fmt]
        print(
            f"  {fmt:<12} dt={info.dt_code:<2} K={info.k_elems:<2} "
            f"scale={info.scale_type:<4} ({info.scale_bytes}B) out={info.c_dtype:<5} "
            f"| {info.conversion_note}"
        )
    print("\nUnsupported dataset formats:")
    for fmt, reason in UNSUPPORTED_FORMAT_REASONS.items():
        print(f"  {fmt:<12} {reason}")
    return 0


def _cmd_run(args) -> int:
    ok, reason = validate_dp_top_widths(args.local_w, args.global_w)
    if not ok:
        raise ValueError(f"Invalid dp_top widths: {reason}")

    output_dir = args.output_dir
    if output_dir is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        output_dir = DEFAULT_RUNS_ROOT / f"{stamp}_L{args.local_w}_G{args.global_w}"

    build = build_dp_top_harness(
        k_fp16=16,
        local_w=args.local_w,
        global_w=args.global_w,
        verilator_bin=args.verilator,
        jobs=args.jobs,
        rebuild=args.rebuild,
    )
    run_evaluation(
        build=build,
        dataset_dir=args.dataset_dir,
        output_dir=output_dir,
        formats=_parse_formats(args.formats),
        max_cases=args.max_cases,
        eval_b200=not args.no_eval,
        b200_dir=args.b200_dir,
        command=sys.argv,
    )
    return 0


def _cmd_sweep(args) -> int:
    output_dir = args.output_dir
    if output_dir is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        output_dir = DEFAULT_RUNS_ROOT / f"sweep_{stamp}"

    run_width_sweep(
        dataset_dir=args.dataset_dir,
        output_dir=output_dir,
        local_widths=_parse_int_list(args.local_widths),
        global_widths=_parse_int_list(args.global_widths),
        formats=_parse_formats(args.formats),
        b200_dir=args.b200_dir,
        verilator_bin=args.verilator,
        jobs=args.jobs,
        keep_bins=not args.drop_bins,
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="List supported formats and conversion rules")
    p_list.set_defaults(func=_cmd_list)

    p_run = sub.add_parser("run", help="Run a single (LOCAL_W, GLOBAL_W) point")
    p_run.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    p_run.add_argument("--b200-dir", type=Path, default=None)
    p_run.add_argument("--formats", default="all")
    p_run.add_argument("--output-dir", type=Path, default=None)
    p_run.add_argument("--local-w", type=int, default=28, help="S3 LOCAL_W (default: 28, min: 27)")
    p_run.add_argument("--global-w", type=int, default=40, help="S6 GLOBAL_W (default: 40, min: max(L+5, 34))")
    p_run.add_argument("--max-cases", type=int, default=0)
    p_run.add_argument("--no-eval", action="store_true", help="Skip B200/golden evaluation report")
    p_run.add_argument("--verilator", default=None)
    p_run.add_argument("--jobs", type=int, default=8)
    p_run.add_argument("--rebuild", action="store_true")
    p_run.set_defaults(func=_cmd_run)

    p_sweep = sub.add_parser("sweep", help="Sweep S3 (LOCAL_W) x S6 (GLOBAL_W) vs B200")
    p_sweep.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    p_sweep.add_argument("--b200-dir", type=Path, default=None)
    p_sweep.add_argument("--formats", default="all")
    p_sweep.add_argument("--output-dir", type=Path, default=None)
    p_sweep.add_argument("--local-widths", default="27,28,29,30,32,34", help="Comma-separated LOCAL_W values")
    p_sweep.add_argument("--global-widths", default="34,36,38,40,44,48", help="Comma-separated GLOBAL_W values")
    p_sweep.add_argument("--drop-bins", action="store_true", help="Delete per-point dut_out.bin after evaluation")
    p_sweep.add_argument("--verilator", default=None)
    p_sweep.add_argument("--jobs", type=int, default=8)
    p_sweep.set_defaults(func=_cmd_sweep)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
