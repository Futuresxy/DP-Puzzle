#!/usr/bin/env python3
"""v2.0 unified DP power campaign runner (frozen RTL -> VCS GLS SAIF -> Power Compiler).

Consumes:
  - A v2.0 DC synthesis run (`hw/dc_syn/runs/dc_<top>_<MMDDHHMM>/`)
  - The matching v2.0 Verilator verification run (`test/runs/dp_top_eval/.../<profile>/`)
  - Unified binary workload (`test/testdata_arch/data/dataset_power_multik_v1/`)

Zero CModel / inputs.txt / iverilog dependency. Supports arbitrary DP ratio profiles
(including `dp_top_q32` with no HiF4 ports) and arbitrary frequencies (1.0 GHz, 1.41 GHz, etc.).
"""
import argparse
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[3]
POWER = ROOT / "hw/power"
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "test"), str(ROOT / "hw/dc_syn/scripts")]

from dp_rtl_gate import verify_v2_dp_export  # noqa: E402
from eda_paths import find_run, validate_run_path  # noqa: E402
from dp_top_eval.builder import LINT_CONFIG  # noqa: E402
from report_dc import power_input_fingerprints  # noqa: E402
from dp_top_eval.registry import (  # noqa: E402
    profile_native_k,
    profile_supported_formats,
)
from v2_vectors import export_power_vectors, render_power_tb  # noqa: E402

DEFAULT_DATASET_DIR = ROOT / "test/testdata_arch/data/dataset_power_multik_v1"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_petile_helpers():
    manifest_path = ROOT / "dependencies/petile-power.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    directory = ROOT / manifest["directory"]
    if not directory.is_dir():
        raise FileNotFoundError(
            f"Pinned power helpers missing at {directory}; run hw/power/scripts/setup_dependency.py first"
        )
    for name, entry in manifest["files"].items():
        if file_sha256(directory / name) != entry["sha256"]:
            raise ValueError("Pinned power dependency changed: " + name)
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))
    return directory


def execute_cmd(cmd: List[str], cwd: Path, logfile: Path, setup_script: str = "", *, append=False) -> None:
    cwd.mkdir(parents=True, exist_ok=True)
    actual = cmd
    if setup_script:
        actual = [
            "bash", "-c",
            "source \"$1\" >/dev/null || exit $?\nshift\nexec \"$@\"", "power-launch", setup_script, *cmd,
        ]
    with logfile.open("a" if append else "w", encoding="utf-8") as stream:
        stream.write("COMMAND " + shlex.join(list(map(str, cmd))) + "\n")
        stream.flush()
        result = subprocess.run(actual, cwd=cwd, stdout=stream, stderr=subprocess.STDOUT, timeout=3600)
    if result.returncode != 0:
        raise RuntimeError(f"Command failed ({result.returncode}); see {logfile}")


def parse_power_report_mw(text: str) -> Dict[str, float]:
    from power_report import parse_power

    power = parse_power(text)
    return {
        "internal_mw": power["internal"] * 1000,
        "switching_mw": power["switching"] * 1000,
        "dynamic_mw": (power["internal"] + power["switching"]) * 1000,
        "static_mw": power["leakage"] * 1000,
        "total_mw": power["total"] * 1000,
    }


def check_annotation_report(text: str) -> Dict[str, int]:
    """Require 100.00% explicit SAIF annotation on Nets, Ports, and Pins (0 inferred/default)."""
    counts: Dict[str, int] = {}
    for kind in ("Nets", "Ports", "Pins"):
        match = re.search(
            r"^\s*" + kind + r"\s+(\d+)\(100\.00%\)\s+0\(0\.00%\)\s+0\(0\.00%\)\s+(\d+)",
            text,
            re.M,
        )
        if not match or match.group(1) != match.group(2) or int(match.group(1)) == 0:
            raise ValueError(f"Activity annotation is not 100% explicit for {kind}")
        counts[kind] = int(match.group(1))
    return counts


def check_sim_output(work_dir: Path, sim_dir: Path, total_count: int, expected_duration_fs: int) -> dict:
    """Verify simulation PASS markers, 512-cycle window duration, and exact result rows."""
    log_text = (sim_dir / "simulation.log").read_text(encoding="utf-8", errors="replace")
    pass_marker = f"POWER_SIM_PASS accepted={total_count} checked={total_count} workload=1024 latency=8"
    win_marker = f"POWER_WINDOW_PASS duration_fs={expected_duration_fs}"
    if pass_marker not in log_text or "POWER_INIT_PASS" not in log_text or win_marker not in log_text:
        raise ValueError(f"Simulation markers missing in {sim_dir / 'simulation.log'}")
    if re.search(r"\bFAIL\b|FATAL|\bERROR\b", log_text):
        raise ValueError(f"Simulation reported FAIL/FATAL/ERROR in {sim_dir / 'simulation.log'}")

    window = dict(line.split("=", 1) for line in (sim_dir / "window.txt").read_text(encoding="utf-8").splitlines() if "=" in line)
    if (int(window.get("duration_fs", -1)) != expected_duration_fs or
            int(window["end_fs"]) - int(window["start_fs"]) != expected_duration_fs or
            2 * 512 * int(window["half_period_fs"]) != expected_duration_fs):
        raise ValueError(f"Window duration mismatch: {window} vs expected {expected_duration_fs}")

    expected_rows = (work_dir / "expected.txt").read_text(encoding="utf-8").splitlines()
    actual_rows = (sim_dir / "results.txt").read_text(encoding="utf-8").splitlines()
    if len(expected_rows) != total_count or len(actual_rows) != total_count:
        raise ValueError(f"Row count mismatch: actual={len(actual_rows)} expected={len(expected_rows)} total={total_count}")
    for idx, (act, exp) in enumerate(zip(actual_rows, expected_rows)):
        if act.split() != [str(idx)] + exp.split():
            raise ValueError(f"Numerical mismatch at row {idx}: got '{act}' expected '{idx} {exp}'")
    return window


def load_dc_run(dc_run_dir: Path, *, replay_only: bool, allow_timing_fail: bool) -> dict:
    dc_run_dir = dc_run_dir.absolute()
    validate_run_path(ROOT / "hw/dc_syn/runs", dc_run_dir)
    resolved = json.loads((dc_run_dir / "inputs/resolved.json").read_text())
    gate = resolved["gate"]
    if gate.get("gate_mode") != "v2_dp_top_eval":
        raise ValueError("Power requires a v2 DC run")
    verified_gate = verify_v2_dp_export(
        gate["verify_run"], profile=gate["profile"], root=ROOT, top_mode=gate["top_mode"],
        frozen_export=gate["export_id"],
    )
    if gate != verified_gate:
        raise ValueError("DC and RTL verification configuration or evidence differ")
    top = gate["top"]
    summary = None
    if not replay_only:
        state = json.loads((dc_run_dir / "state.json").read_text())
        summary = json.loads((dc_run_dir / "summary.json").read_text())
        if state["phase"] != "finished" or not summary["synthesis_valid"]:
            raise ValueError("Power requires completed valid DC synthesis")
        if not summary["flow_pass"] and not (allow_timing_fail and summary["timing_status"] == "FAIL"
                                              and not summary["electrical_violations"]
                                              and (summary.get("multi_vt") or {}).get("status", "PASS") == "PASS"):
            raise ValueError("DC timing, electrical or Vt gate failed")
        if summary["power_input_sha256"] != power_input_fingerprints(dc_run_dir, resolved):
            raise ValueError("DC outputs changed since synthesis")

    netlist_dir = dc_run_dir / "netlist"
    return {
        "dc_run_dir": dc_run_dir,
        "resolved": resolved,
        "summary": summary,
        "gate": verified_gate,
        "top": top,
        "profile": verified_gate["profile"],
        "ratio": verified_gate["ratio"],
        "period_ns": float(resolved["constraints"]["period_ns"]),
        "clock_slew_ns": float(resolved["constraints"]["clock_transition_ns"]),
        "target_dbs": resolved["target_dbs"],
        "mapped_verilog": netlist_dir / f"{top}_mapped.v",
        "ddc": netlist_dir / f"{top}.ddc",
        "sdc": netlist_dir / f"{top}.sdc",
    }


def resolve_workload_gate(dc_gate: dict, verify_run: Path | None) -> dict:
    if verify_run is None:
        return dc_gate
    workload_gate = verify_v2_dp_export(
        verify_run, profile=dc_gate["profile"], root=ROOT, top_mode=dc_gate["top_mode"],
        frozen_export=dc_gate["export_id"],
    )
    expected = dict(dc_gate, verify_run=workload_gate["verify_run"],
                    verification_sha256=workload_gate["verification_sha256"])
    if workload_gate != expected:
        raise ValueError("Workload verification does not match the DC design")
    return workload_gate


def run_rtl_reference_verilator(
    *,
    build_dir: Path,
    work_dir: Path,
    tb_text: str,
    gate: dict,
    verilator_bin: str,
    total_count: int,
    expected_duration_fs: int,
) -> dict:
    """Compile and run the frozen RTL to record expected.txt for gate replay."""
    rtl_sim_dir = work_dir / "rtl"
    rtl_sim_dir.mkdir(parents=True, exist_ok=True)
    tb_path = build_dir / "tb_rtl.sv"
    obj_dir = build_dir / "verilator_rtl_obj"
    exe = obj_dir / "Vdp_power_tb"
    if not exe.is_file():
        tb_path.write_text(tb_text, encoding="utf-8")
        cmd = [
            verilator_bin,
            "--binary", "--timing", "-j", "4",
            "-Wno-WIDTH", "-Wno-TIMESCALEMOD", "-Wno-UNUSEDSIGNAL", "-Wno-DECLFILENAME", "-Wno-STMTDLY",
            "+define+RTL_RECORD_MODE",
            "--top-module", "dp_power_tb",
            "--Mdir", str(obj_dir),
            *[f"-I{d}" for d in gate["include_dirs"]],
            str(LINT_CONFIG), str(tb_path),
            *gate["sources"],
        ]
        execute_cmd(cmd, build_dir, work_dir.parent / "build.log", append=True)
    execute_cmd([str(exe)], rtl_sim_dir, rtl_sim_dir / "simulation.log")
    return check_sim_output(work_dir, rtl_sim_dir, total_count, expected_duration_fs)


def compile_and_run_vcs_gls(
    *,
    build_dir: Path,
    work_dir: Path,
    tb_text: str,
    dc_info: dict,
    machine: dict,
    total_count: int,
    expected_duration_fs: int,
    prime_count: int = 0,
) -> dict:
    """Compile mapped netlist in VCS, verify every cycle against expected.txt, and capture native SAIF."""
    tb_path = build_dir / "tb_gate.sv"
    simv = build_dir / "simv"
    if not simv.is_file():
        tb_path.write_text(tb_text, encoding="utf-8")
        if not dc_info["mapped_verilog"].is_file():
            raise FileNotFoundError(f"Missing DC mapped netlist: {dc_info['mapped_verilog']}")
        cmd = [
            machine["vcs"], "-full64", "-sverilog", "-debug_access+all", "+vcs+saif_libcell",
            "+define+POWER_NATIVE_SAIF", "+notimingcheck", "+delay_mode_zero", "-timescale=1fs/1fs",
            "-top", "dp_power_tb", str(tb_path), str(dc_info["mapped_verilog"]),
            *machine["cell_models"], "-o", str(simv),
        ]
        execute_cmd(cmd, build_dir, work_dir.parent / "build.log", machine.get("setup_script", ""), append=True)
    gate_dir = work_dir / "gate"
    gate_dir.mkdir(parents=True, exist_ok=True)
    sim_log = gate_dir / "simulation.log"
    cmd = [str(simv), "-no_save"]
    if prime_count:
        cmd.append("+dp_power_prime")
    execute_cmd(cmd, gate_dir, sim_log, machine.get("setup_script", ""))
    if prime_count and f"POWER_PRIME_PASS accepted={prime_count}" not in sim_log.read_text():
        raise ValueError(f"Gate simulation priming was not confirmed in {sim_log}")
    return check_sim_output(work_dir, gate_dir, total_count, expected_duration_fs)


def run_power_compiler_and_audit(
    *,
    work_dir: Path,
    dc_info: dict,
    machine: dict,
    fmt: str,
    native_k: int,
    timing_info: dict,
    window: dict,
) -> dict:
    """Audit gate-level SAIF, run Synopsys Power Compiler on original DDC, and compute mW & pJ/MAC."""
    from netlist_activity import power_pin_scopes
    from saif_activity import read_saif, expand_leaf_aliases, write_saif, audit_saif
    from power_report import tcl, pin_activities
    scope = "dp_power_tb/dut"
    netlist = dc_info["mapped_verilog"]
    duration_fs = timing_info["window_duration_fs"]
    duration_s = duration_fs * 1e-15
    period_ns_actual = timing_info["period_fs"] * 1e-6

    scopes = power_pin_scopes(netlist, [Path(p) for p in machine["cell_models"]], dc_info["top"], scope)
    native_saif = work_dir / "gate/activity.saif"
    raw = read_saif(native_saif)
    aliases = expand_leaf_aliases(raw, netlist, dc_info["top"], scopes, scope)
    saif = native_saif
    if aliases:
        saif = work_dir / "activity.saif"
        write_saif(saif, raw)
        with native_saif.open("rb") as source, gzip.open(work_dir / "native.saif.gz", "wb") as target:
            shutil.copyfileobj(source, target)
    audit, parsed = audit_saif(saif, scopes, duration_fs, scope)
    top_body = re.search(r"\bmodule\s+" + re.escape(dc_info["top"]) + r"\s*\(.*?\);(.*?)endmodule",
                         netlist.read_text(), re.S)[1]
    for width, names in re.findall(r"\b(?:input|output)\s*(\[[^]]+\])?\s*([^;]+);", top_body):
        indices = [None]
        if width:
            hi, lo = map(int, re.findall(r"\d+", width))
            indices = range(min(hi, lo), max(hi, lo) + 1)
        for name in names.split(","):
            for index in indices:
                suffix = f"[{index}]" if index is not None else ""
                pin = f"{scope}/{name.strip()}{suffix}"
                value = parsed["signals"].get(pin)
                if not value or value.get("TX", 0) or value.get("TZ", 0):
                    raise ValueError("Missing or unknown top port bit: " + pin)
    with saif.open("rb") as source, gzip.open(work_dir / "activity.saif.gz", "wb") as target:
        shutil.copyfileobj(source, target)

    params = {
        "ddc": dc_info["ddc"],
        "top": dc_info["top"],
        "scope": scope,
        "saif_file": work_dir / "activity.saif.gz",
        "clock_name": "clock",
        "clock_slew_ns": dc_info["clock_slew_ns"],
    }
    cfg = "\n".join(f"set {k} {tcl(v)}" for k, v in params.items())
    cfg += "\nset databases [list " + " ".join(tcl(p) for p in dc_info["target_dbs"]) + "]\n"
    (work_dir / "config.tcl").write_text(cfg, encoding="utf-8")

    execute_cmd(
        [machine["dc_shell"], "-no_home_init", "-no_local_init", "-f", str(POWER / "tcl/power.tcl")],
        work_dir,
        work_dir / "power_compiler.log",
        machine.get("setup_script", ""),
    )
    pc_log = (work_dir / "power_compiler.log").read_text(encoding="utf-8", errors="replace")
    if "DP_POWER_COMPILER_PASS" not in pc_log or re.search(r"^Error:", pc_log, re.M):
        raise ValueError("Power Compiler did not complete cleanly")

    counts = check_annotation_report((work_dir / "activity.rpt").read_text(encoding="utf-8"))
    pins = pin_activities(work_dir / "pin_activity.rpt")
    clocks = pin_activities(work_dir / "clock_activity.rpt")
    expected_pins = {
        inst[len(scope) + 1 :] + "/" + pin
        for inst, names in scopes.items()
        if inst != scope
        for pin in names
    }
    if set(pins) != expected_pins or len(pins) != counts["Pins"]:
        raise ValueError("Power Compiler pin inventory differs from mapped netlist")
    for name, act in (pins | clocks).items():
        val = parsed["signals"].get(scope + "/" + name)
        if val is None or act["origin"] != "simulated":
            raise ValueError("Activity did not come from SAIF: " + name)
        if (
            not math.isclose(val["TC"] / duration_s, act["density_per_second"], rel_tol=1e-4, abs_tol=1e-4)
            or abs(val["T1"] / parsed["duration_ticks"] - act["duty"]) > 1e-5
        ):
            raise ValueError("Pin probability/density mismatch: " + name)

    # Verify clock transitions
    if not math.isclose(clocks["clock"]["density_per_second"], 2 * timing_info["frequency_hz"], rel_tol=1e-4):
        raise ValueError("Root clock activity differs from the actual simulation frequency")
    clock_slew = dc_info["clock_slew_ns"]
    transitions = {}
    for line in (work_dir / "clock_transitions.rpt").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^(\S+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", line)
        if m:
            transitions[m.group(1)] = list(map(float, m.groups()[1:]))
    if set(transitions) != set(clocks) or any(abs(v - clock_slew) > 1e-5 for row in transitions.values() for v in row):
        raise ValueError("Clock transition audit failed")

    power_report = (work_dir / "power.rpt").read_text(encoding="utf-8")
    pc_version = re.search(r"^Version:\s*(\S+)", power_report, re.M)
    if not pc_version:
        raise ValueError("Power Compiler version is missing from power.rpt")
    pw = parse_power_report_mw(power_report)
    # Energy per MAC (pJ/MAC) = (Total_mW * Period_ns) / native_K   (since 1 mW * 1 ns = 1 pJ)
    pj_per_mac = pw["total_mw"] * period_ns_actual / native_k
    area_um2 = dc_info["summary"]["area"]["total_cell_area_um2"] if dc_info["summary"] else None
    result = {
        "status": "PASS",
        "top": dc_info["top"],
        "profile": dc_info["profile"],
        "format": fmt,
        "native_k": native_k,
        "dc_run": str(dc_info["dc_run_dir"].relative_to(ROOT)),
        "export_id": dc_info["gate"]["export_id"],
        "technology": dc_info["resolved"]["technology"]["technology_id"],
        "pvt": dc_info["resolved"]["technology"]["pvt"],
        "dc_flow_pass": dc_info["summary"]["flow_pass"],
        "power_compiler_version": pc_version[1],
        "frequency_mhz": timing_info["frequency_hz"] / 1e6,
        "period_ns": period_ns_actual,
        "duration_ns": duration_fs * 1e-6,
        "area_um2": area_um2,
        **pw,
        "pj_per_mac": pj_per_mac,
        "annotated_pins": len(pins),
        "annotation": counts,
        "clock_pins": len(clocks),
        "inactive_clock_pins": sum(row["density_per_second"] == 0 for row in clocks.values()),
        "saif_audit": audit,
        "window": window,
        "alias_count": len(aliases),
        "aliases": aliases,
        "clock_slew_ns": clock_slew,
        "finished_utc": utc_now(),
    }

    # Write concise single-point README.md
    (work_dir / "README.md").write_text(
        f"# Power Point: `{dc_info['top']} / {fmt} (K={native_k})`\n\n"
        f"- **DC Run**: `{result['dc_run']}` (`area={area_um2} µm²`)\n"
        f"- **Workload**: `dataset_power_multik_v1/{fmt}/K{native_k}` (first 1,024 Qwen3-8B slices; window `[256, 768)` = `{result['duration_ns']:.3f} ns` @ `{result['frequency_mhz']:.2f} MHz`)\n"
        f"- **Power (mW)**: Internal=`{pw['internal_mw']:.4f}`, Switching=`{pw['switching_mw']:.4f}`, "
        f"Dynamic=`{pw['dynamic_mw']:.4f}`, Static=`{pw['static_mw']:.4f}`, **Total=`{pw['total_mw']:.4f}`**\n"
        f"- **Efficiency**: **`{pj_per_mac:.5f} pJ/MAC`**\n"
        f"- **Audit**: Nets/Ports/Pins=`100% explicit` (`{counts}`), Inactive Clock Pins=`{result['inactive_clock_pins']}/{result['clock_pins']}`\n"
        f"- **Scope**: Post-synthesis, zero-delay gate-level SAIF, pre-CTS/pre-route.\n",
        encoding="utf-8",
    )

    return result


def write_campaign_summary(campaign: Path, dc_info: dict, results: List[dict]) -> None:
    fields = [
        "top", "profile", "format", "native_k", "frequency_mhz", "area_um2", "internal_mw",
        "switching_mw", "dynamic_mw", "static_mw", "total_mw", "pj_per_mac", "inactive_clock_pins",
        "clock_pins", "status",
    ]
    save_json(
        campaign / "power_summary.json",
        {
            "campaign": campaign.name,
            "top": dc_info["top"],
            "profile": dc_info["profile"],
            "dc_run": str(dc_info["dc_run_dir"].relative_to(ROOT)),
            "period_ns": dc_info["period_ns"],
            "workload_verification": dc_info["workload_verification"],
            "points": [
                {key: result[key] for key in (*fields, "dc_flow_pass", "error") if key in result}
                for result in results
            ],
            "finished_utc": utc_now(),
        },
    )
    if results:
        with (campaign / "power_summary.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            for r in results:
                w.writerow(r)
    lines = [
        f"# Power Campaign: `{campaign.name}`",
        "",
        f"- **Top / Profile**: `{dc_info['top']}` / `{dc_info['profile']}` (`{dc_info['ratio']}`)",
        f"- **DC Run**: `{dc_info['dc_run_dir'].relative_to(ROOT)}` (`period={dc_info['period_ns']} ns`)",
        f"- **Scope**: Post-synthesis, zero-delay gate-level SAIF, 512 steady-state cycles, pre-CTS/pre-route.",
        "",
        "| Format | Native K | Dynamic (mW) | Static (mW) | Total (mW) | pJ/MAC | Inactive Clocks | Status |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ]
    for r in results:
        if "total_mw" in r:
            lines.append(
                f"| `{r['format']}` | {r['native_k']} | {r['dynamic_mw']:.4f} | {r['static_mw']:.4f} | "
                f"**{r['total_mw']:.4f}** | **{r['pj_per_mac']:.5f}** | "
                f"{r['inactive_clock_pins']}/{r['clock_pins']} | **{r['status']}** |"
            )
        else:
            lines.append(f"| `{r['format']}` | {r['native_k']} | - | - | - | - | - | **{r['status']}** |")
    (campaign / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    phase = "failed" if any(result["status"] == "FAILED" for result in results) else "finished"
    save_json(campaign / "state.json", {
        "phase": phase,
        "finished_utc": datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"),
    })


def finish_point(work, result):
    logs = [work / name for name in ("rtl/simulation.log", "gate/simulation.log", "power_compiler.log")]
    with (work / "run.log").open("w") as combined:
        for log in logs:
            if log.is_file():
                combined.write(f"\n--- {log.relative_to(work)} ---\n")
                combined.write(log.read_text(errors="replace"))
    save_json(work / "power_audit.json", result)
    for subdir in ("rtl", "gate"):
        if (work / subdir).is_dir():
            shutil.rmtree(work / subdir)
    for name in (
        "vectors.txt", "expected.txt", "workload_expected.txt", "activity.saif",
        "config.tcl", "pin_activity.rpt", "clock_activity.rpt", "clock_transitions.rpt",
        "activity.rpt", "activity_missing.rpt", "timing.rpt", "power_compiler.log",
        "command.log", "filenames.log",
    ):
        (work / name).unlink(missing_ok=True)


def run_campaign(args):
    replay_only = args.prepare_only or args.rtl_only
    dc_info = load_dc_run(args.dc_run, replay_only=replay_only, allow_timing_fail=args.allow_timing_fail)
    ratio = dc_info["ratio"]
    supported = profile_supported_formats(
        ratio["num_base_groups"], ratio["num_qe_groups"],
        ratio["num_q_groups"], ratio["num_e_groups"], ratio["enable_int8"],
    )
    formats = list(supported) if args.formats == "all" else [fmt.strip() for fmt in args.formats.split(",")]
    if not formats or len(set(formats)) != len(formats) or any(fmt not in supported for fmt in formats):
        raise ValueError(f"Select distinct supported formats for {dc_info['profile']}: {', '.join(supported)}")
    workload_gate = resolve_workload_gate(dc_info["gate"], args.workload_verify_run)
    verify_dir = ROOT / workload_gate["verify_run"]
    verify_meta = json.loads((verify_dir / "run_meta.json").read_text())
    dataset_dir = args.dataset_dir.resolve()
    if dataset_dir != Path(verify_meta["dataset"]["dir"]).resolve():
        raise ValueError("Power dataset must match the native-K verification dataset")
    dc_info["workload_verification"] = {
        "verify_run": workload_gate["verify_run"],
        "verification_sha256": workload_gate["verification_sha256"],
        "dataset_manifest_sha256": file_sha256(dataset_dir / "manifest.json"),
    }
    machine = json.loads(args.machine.read_text()) if args.machine else {}
    verilator_bin = args.verilator or machine.get("verilator") or verify_meta["simulator"]["bin"]
    if not replay_only:
        load_petile_helpers()
        if not all(machine.get(key) for key in ("vcs", "dc_shell", "cell_models")):
            raise ValueError("GLS and Power Compiler need vcs, dc_shell and cell_models in --machine JSON")
        for name in ("vcs", "dc_shell"):
            if not Path(machine[name]).is_absolute() or not Path(machine[name]).is_file():
                raise ValueError(f"Use the explicit absolute machine path for {name}")
        for model in machine["cell_models"]:
            if not Path(model).is_absolute() or not Path(model).is_file():
                raise ValueError("A standard-cell simulation model is unavailable")
    campaign = find_run(POWER / "runs", args.run_id, getattr(args, "lab", None))
    campaign.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="build_", dir=campaign) as scratch:
        build_dir = Path(scratch)
        template = POWER / "tb/dp_power_tb.sv.in"
        tb_rtl, timing = render_power_tb(template_path=template, top=dc_info["top"], ratio=ratio,
                                         period_ns=dc_info["period_ns"], dut_parameters=dc_info["gate"]["parameters"])
        tb_gate, _ = render_power_tb(template_path=template, top=dc_info["top"], ratio=ratio,
                                     period_ns=dc_info["period_ns"])
        if args.prepare_only:
            (campaign / "tb_rtl.sv").write_text(tb_rtl)
            (campaign / "tb_gate.sv").write_text(tb_gate)
        results = []
        for fmt in formats:
            native_k = profile_native_k(fmt, ratio["num_base_groups"], ratio["num_qe_groups"],
                                        ratio["num_q_groups"], ratio["num_e_groups"])
            point = campaign / f"{dc_info['top']}__{fmt}"
            result = {"top": dc_info["top"], "profile": dc_info["profile"], "format": fmt, "native_k": native_k}
            try:
                meta = export_power_vectors(dataset_dir=dataset_dir, verify_run_dir=verify_dir, work_dir=point,
                                            top=dc_info["top"], ratio=ratio, fmt=fmt)
                result.update(status="PREPARED", workload=meta, timing=timing,
                              workload_verification=dc_info["workload_verification"])
                if not args.prepare_only:
                    rtl_window = run_rtl_reference_verilator(
                        build_dir=build_dir, work_dir=point, tb_text=tb_rtl, gate=dc_info["gate"],
                        verilator_bin=verilator_bin, total_count=meta["total_count"],
                        expected_duration_fs=timing["window_duration_fs"],
                    )
                    result.update(status="RTL_PASS", rtl_checked=meta["total_count"], rtl_window=rtl_window,
                                  rtl_results_sha256=file_sha256(point / "rtl/results.txt"))
                if not replay_only:
                    prime_count = meta["init_count"] if args.prime_gate else 0
                    window = compile_and_run_vcs_gls(build_dir=build_dir, work_dir=point, tb_text=tb_gate,
                                                    dc_info=dc_info, machine=machine, total_count=meta["total_count"],
                                                    expected_duration_fs=timing["window_duration_fs"],
                                                    prime_count=prime_count)
                    result.update(run_power_compiler_and_audit(work_dir=point, dc_info=dc_info, machine=machine,
                                                               fmt=fmt, native_k=native_k, timing_info=timing, window=window))
                    if dc_info["summary"]["power_input_sha256"] != power_input_fingerprints(dc_info["dc_run_dir"], dc_info["resolved"]):
                        raise ValueError("DC outputs changed during power analysis")
                    result["dc_power_input_sha256"] = dc_info["summary"]["power_input_sha256"]
                    result["gls_checked"] = meta["total_count"]
                    result["gls_priming_cycles"] = prime_count
                    result["gls_results_sha256"] = file_sha256(point / "gate/results.txt")
                if not args.prepare_only:
                    finish_point(point, result)
                else:
                    save_json(point / "power_audit.json", result)
            except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
                results.append({"format": fmt, "native_k": native_k, "status": "FAILED", "error": str(error)})
                write_campaign_summary(campaign, dc_info, results)
                raise
            results.append(result)
            print(f"{result['status']} {point.name}", flush=True)
        write_campaign_summary(campaign, dc_info, results)
    print(f"CAMPAIGN DONE: {campaign / 'README.md'}")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dc-run", required=True, type=Path, help="v2.0 DC run directory")
    parser.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    parser.add_argument("--workload-verify-run", type=Path,
                        help="Use a fresh workload verification run for the same frozen DC design")
    parser.add_argument("--formats", default="all", help="Comma-separated formats or 'all'")
    parser.add_argument("--machine", type=Path, help="Local VCS, DC and standard-cell model bindings")
    parser.add_argument("--verilator", help="Override the Verilator executable from the verification run")
    parser.add_argument("--run-id", required=True, help="New power_<name> run ID")
    parser.add_argument("--lab", help="Output experiment version <experiment>/YYYY-MM-DD-vN")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare-only", action="store_true", help="Export vectors and TB without simulation")
    mode.add_argument("--rtl-only", action="store_true", help="Run frozen RTL replay only")
    parser.add_argument("--allow-timing-fail", action="store_true", help="Power diagnostic on a DC timing failure")
    parser.add_argument("--prime-gate", action="store_true",
                        help="Exercise all supported modes with legal zero inputs before checked gate replay")
    args = parser.parse_args()
    if not re.fullmatch(r"power_[A-Za-z0-9_]+", args.run_id):
        parser.error("Use an explicit power_<name> run ID")
    try:
        return run_campaign(args)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Power flow failed: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
