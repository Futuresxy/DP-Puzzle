#!/usr/bin/env python3
"""v2.0 unified DP power campaign runner (frozen RTL -> VCS GLS SAIF -> Power Compiler).

Consumes:
  - A v2.0 DC synthesis run (`hw/dc_syn/runs/dc_<top>_<MMDDHHMM>/`)
  - The matching v2.0 Verilator verification run (`test/runs/dp_top_eval/.../<profile>/`)
  - Unified binary workload (`test/testdata_arch/data/dataset_power_multik_v1/`)

Zero CModel / inputs.txt / iverilog dependency. Supports arbitrary DP ratio profiles
(including `dp_top_q64` with no HiF4 ports) and arbitrary frequencies (1.0 GHz, 1.41 GHz, etc.).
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
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[3]
POWER = ROOT / "hw/power"
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "test"), str(POWER / "scripts")]

from dp_rtl_gate import verify_v2_dp_export  # noqa: E402
from dp_top_eval.registry import (  # noqa: E402
    FORMAT_ORDER,
    profile_native_k,
    profile_supported_formats,
)
from v2_vectors import export_power_vectors, render_power_tb  # noqa: E402

DEFAULT_DATASET_DIR = ROOT / "test/testdata_arch/data/dataset_power_multik_v1"
POWER_UNIT_TO_MW = {"w": 1e3, "mw": 1.0, "uw": 1e-3, "nw": 1e-6, "pw": 1e-9}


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
    from netlist_activity import power_pin_scopes
    from saif_activity import read_saif, expand_leaf_aliases, write_saif, audit_saif
    from power_report import tcl, pin_activities
    return power_pin_scopes, read_saif, expand_leaf_aliases, write_saif, audit_saif, tcl, pin_activities


def execute_cmd(cmd: List[str], cwd: Path, logfile: Path, setup_script: str = "") -> None:
    cwd.mkdir(parents=True, exist_ok=True)
    actual = cmd
    if setup_script:
        actual = [
            "bash", "-c",
            "source " + shlex.quote(setup_script) + " >/dev/null 2>&1\nexec " + shlex.join(list(map(str, cmd))),
        ]
    with logfile.open("w", encoding="utf-8") as stream:
        stream.write("COMMAND " + shlex.join(list(map(str, cmd))) + "\n")
        stream.flush()
        result = subprocess.run(actual, cwd=cwd, stdout=stream, stderr=subprocess.STDOUT, timeout=3600)
    if result.returncode != 0:
        raise RuntimeError(f"Command failed ({result.returncode}); see {logfile}")


def parse_power_report_mw(text: str) -> Dict[str, float]:
    """Parse Synopsys Power Compiler `report_power` total row into mW (unit-aware)."""
    # Extract unit scale from header if present, e.g. "Dynamic Power Units = 1mW" / "Leakage Power Units = 1nW"
    dyn_unit = 1.0
    leak_unit = 1.0
    m_dyn = re.search(r"Dynamic Power Units\s*=\s*([0-9.eE+-]+)\s*([munp]?W)", text, re.I)
    if m_dyn:
        dyn_unit = float(m_dyn.group(1)) * POWER_UNIT_TO_MW[m_dyn.group(2).lower()]
    m_leak = re.search(r"Leakage Power Units\s*=\s*([0-9.eE+-]+)\s*([munp]?W)", text, re.I)
    if m_leak:
        leak_unit = float(m_leak.group(1)) * POWER_UNIT_TO_MW[m_leak.group(2).lower()]

    # Match summary Total row: "Total   <int> <u?>  <sw> <u?>  <leak> <u?>  <tot> <u?>"
    num_u = r"([0-9.eE+-]+)\s*([munp]?W)?"
    row = re.search(
        rf"^\s*Total\s+{num_u}\s+{num_u}\s+{num_u}\s+{num_u}",
        text,
        re.M,
    )
    if not row:
        raise ValueError("Cannot parse Total power row from power.rpt")

    def to_mw(val_s: str, unit_s: Optional[str], default_scale: float) -> float:
        scale = POWER_UNIT_TO_MW[unit_s.lower()] if unit_s else default_scale
        return float(val_s) * scale

    internal_mw = to_mw(row.group(1), row.group(2), dyn_unit)
    switching_mw = to_mw(row.group(3), row.group(4), dyn_unit)
    static_mw = to_mw(row.group(5), row.group(6), leak_unit)
    total_mw = to_mw(row.group(7), row.group(8), dyn_unit)
    return {
        "internal_mw": internal_mw,
        "switching_mw": switching_mw,
        "dynamic_mw": internal_mw + switching_mw,
        "static_mw": static_mw,
        "total_mw": total_mw,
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
    if int(window.get("duration_fs", -1)) != expected_duration_fs:
        raise ValueError(f"Window duration mismatch: {window} vs expected {expected_duration_fs}")

    expected_rows = (work_dir / "expected.txt").read_text(encoding="utf-8").splitlines()
    actual_rows = (sim_dir / "results.txt").read_text(encoding="utf-8").splitlines()
    if len(expected_rows) != total_count or len(actual_rows) != total_count:
        raise ValueError(f"Row count mismatch: actual={len(actual_rows)} expected={len(expected_rows)} total={total_count}")
    for idx, (act, exp) in enumerate(zip(actual_rows, expected_rows)):
        if act.split() != [str(idx)] + exp.split():
            raise ValueError(f"Numerical mismatch at row {idx}: got '{act}' expected '{idx} {exp}'")
    return window


def load_dc_run(dc_run_dir: Path, verify_run_override: Optional[Path], allow_timing_fail: bool) -> dict:
    dc_run_dir = dc_run_dir.resolve()
    resolved_path = dc_run_dir / "inputs/resolved.json"
    summary_path = dc_run_dir / "summary.json"
    if not resolved_path.is_file():
        raise FileNotFoundError(f"Missing DC resolved.json: {resolved_path}")
    resolved = json.loads(resolved_path.read_text(encoding="utf-8"))
    gate = resolved["gate"]
    top = gate["top"]
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.is_file() else None
    if summary is not None:
        if not summary.get("synthesis_valid"):
            raise ValueError(f"DC run is not synthesis_valid: {dc_run_dir}")
        if not summary.get("flow_pass") and not allow_timing_fail:
            raise ValueError(
                f"DC run did not pass flow_pass (timing={summary.get('timing_status')}, "
                f"electrical={summary.get('electrical_violations')}); pass --allow-timing-fail for diagnostics"
            )

    verify_run = verify_run_override or (ROOT / gate["verify_run"] if gate.get("verify_run") else None)
    if verify_run is None:
        raise ValueError("DC run has no v2.0 verify_run recorded; supply --verify-run explicitly")
    verified_gate = verify_v2_dp_export(
        verify_run,
        profile=gate.get("profile"),
        root=ROOT,
        top_mode=gate.get("top_mode", "wrapper"),
    )
    if verified_gate["rtl_fingerprint"] != gate["rtl_fingerprint"]:
        raise ValueError("Frozen RTL fingerprint differs from DC run resolved.json")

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


def run_rtl_reference_verilator(
    *,
    build_dir: Path,
    work_dir: Path,
    tb_text: str,
    gate: dict,
    verilator_bin: str,
    total_count: int,
    expected_duration_fs: int,
) -> None:
    """Compile and run dp_power_tb in RTL_RECORD_MODE via Verilator (< 2s) to record expected.txt."""
    rtl_sim_dir = work_dir / "rtl"
    rtl_sim_dir.mkdir(parents=True, exist_ok=True)
    tb_path = build_dir / "tb_rtl.sv"
    tb_path.write_text(tb_text, encoding="utf-8")
    obj_dir = build_dir / "verilator_rtl_obj"
    exe = obj_dir / "Vdp_power_tb"
    if not exe.is_file():
        cmd = [
            verilator_bin,
            "--binary", "--timing", "-j", "4",
            "-Wno-WIDTH", "-Wno-TIMESCALEMOD", "-Wno-UNUSEDSIGNAL", "-Wno-DECLFILENAME", "-Wno-STMTDLY",
            "+define+RTL_RECORD_MODE",
            "--top-module", "dp_power_tb",
            "--Mdir", str(obj_dir),
            *[f"-I{d}" for d in gate["include_dirs"]],
            str(tb_path),
            *gate["sources"],
        ]
        execute_cmd(cmd, build_dir, build_dir / "rtl_verilator_compile.log")
    execute_cmd([str(exe)], rtl_sim_dir, rtl_sim_dir / "simulation.log")
    check_sim_output(work_dir, rtl_sim_dir, total_count, expected_duration_fs)


def compile_and_run_vcs_gls(
    *,
    build_dir: Path,
    work_dir: Path,
    tb_text: str,
    dc_info: dict,
    machine: dict,
    total_count: int,
    expected_duration_fs: int,
) -> dict:
    """Compile mapped netlist in VCS, verify every cycle against expected.txt, and capture native SAIF."""
    tb_path = build_dir / "tb_gate.sv"
    tb_path.write_text(tb_text, encoding="utf-8")
    simv = build_dir / "simv"
    if not simv.is_file():
        if not dc_info["mapped_verilog"].is_file():
            raise FileNotFoundError(f"Missing DC mapped netlist: {dc_info['mapped_verilog']}")
        cmd = [
            machine["vcs"], "-full64", "-sverilog", "-debug_access+all", "+vcs+saif_libcell",
            "+define+POWER_NATIVE_SAIF", "+notimingcheck", "+delay_mode_zero", "-timescale=1fs/1fs",
            "-top", "dp_power_tb", str(tb_path), str(dc_info["mapped_verilog"]),
            *machine["cell_models"], "-o", str(simv),
        ]
        execute_cmd(cmd, build_dir, build_dir / "gate_vcs_compile.log", machine.get("setup_script", ""))
    gate_dir = work_dir / "gate"
    gate_dir.mkdir(parents=True, exist_ok=True)
    execute_cmd([str(simv), "-no_save"], gate_dir, gate_dir / "simulation.log", machine.get("setup_script", ""))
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
    power_pin_scopes, read_saif, expand_leaf_aliases, write_saif, audit_saif, tcl, pin_activities = load_petile_helpers()
    scope = "dp_power_tb/dut"
    netlist = dc_info["mapped_verilog"]
    duration_fs = timing_info["window_duration_fs"]
    duration_s = duration_fs * 1e-15
    period_ns_actual = timing_info["period_fs"] * 1e-6

    scopes = power_pin_scopes(netlist, [Path(p) for p in machine["cell_models"]], dc_info["top"], scope)
    raw = read_saif(work_dir / "gate/activity.saif")
    aliases = expand_leaf_aliases(raw, netlist, dc_info["top"], scopes, scope)
    save_json(work_dir / "saif_aliases.json", aliases)
    write_saif(work_dir / "activity.saif", raw)
    audit, parsed = audit_saif(work_dir / "activity.saif", scopes, duration_fs, scope)

    # Compress both native and alias-expanded SAIFs, then drop plain copies
    for src, dst in (("gate/activity.saif", "native.saif.gz"), ("activity.saif", "activity.saif.gz")):
        with (work_dir / src).open("rb") as inp, gzip.open(work_dir / dst, "wb") as out:
            shutil.copyfileobj(inp, out)
    save_json(work_dir / "saif_audit.json", audit | window)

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
    shutil.copyfile(POWER / "tcl/power.tcl", work_dir / "power.tcl")

    execute_cmd(
        [machine["dc_shell"], "-f", str(work_dir / "power.tcl")],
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
    clock_slew = dc_info["clock_slew_ns"]
    transitions = {}
    for line in (work_dir / "clock_transitions.rpt").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^(\S+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)", line)
        if m:
            transitions[m.group(1)] = list(map(float, m.groups()[1:]))
    if set(transitions) != set(clocks) or any(abs(v - clock_slew) > 1e-5 for row in transitions.values() for v in row):
        raise ValueError("Clock transition audit failed")

    pw = parse_power_report_mw((work_dir / "power.rpt").read_text(encoding="utf-8"))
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
        "alias_count": len(aliases),
        "clock_slew_ns": clock_slew,
        "finished_utc": utc_now(),
    }
    save_json(work_dir / "power_audit.json", result)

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

    # Clean up large plain SAIFs after successful compressed archival
    for plain in (work_dir / "gate/activity.saif", work_dir / "activity.saif"):
        if plain.is_file():
            plain.unlink()
    return result


def write_campaign_summary(campaign: Path, dc_info: dict, results: List[dict]) -> None:
    save_json(
        campaign / "power_summary.json",
        {
            "campaign": campaign.name,
            "top": dc_info["top"],
            "profile": dc_info["profile"],
            "dc_run": str(dc_info["dc_run_dir"].relative_to(ROOT)),
            "period_ns": dc_info["period_ns"],
            "points": results,
            "finished_utc": utc_now(),
        },
    )
    if results:
        fields = [
            "top", "profile", "format", "native_k", "frequency_mhz", "area_um2",
            "internal_mw", "switching_mw", "dynamic_mw", "static_mw", "total_mw",
            "pj_per_mac", "inactive_clock_pins", "clock_pins", "status",
        ]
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dc-run", required=True, type=Path, help="v2.0 DC synthesis run directory")
    parser.add_argument("--verify-run", type=Path, help="Override v2.0 Verilator verification run directory")
    parser.add_argument("--dataset-dir", type=Path, default=DEFAULT_DATASET_DIR)
    parser.add_argument("--formats", default="all", help="Comma-separated formats or 'all'")
    parser.add_argument("--machine", type=Path, help="Machine JSON with vcs/dc_shell/verilator/cell_models")
    parser.add_argument("--verilator", default="/opt/verilator/v5.050/bin/verilator")
    parser.add_argument("--run-id", required=True, help="Explicit power_<name> run ID")
    parser.add_argument("--prepare-only", action="store_true", help="Export vectors & TB only (no simulation)")
    parser.add_argument("--rtl-only", action="store_true", help="Run frozen RTL replay & dut_out.bin cross-check only (no VCS/DC)")
    parser.add_argument("--allow-timing-fail", action="store_true", help="Allow diagnostic measurement of non-flow_pass DC run")
    args = parser.parse_args()

    if not re.fullmatch(r"power_[A-Za-z0-9_]+", args.run_id):
        parser.error("Use an explicit power_<name> run ID")

    dc_info = load_dc_run(args.dc_run, args.verify_run, args.allow_timing_fail)
    ratio = dc_info["ratio"]
    supported = profile_supported_formats(
        ratio["num_base_groups"], ratio["num_qe_groups"],
        ratio["num_q_groups"], ratio["num_e_groups"], ratio["enable_int8"],
    )
    if args.formats == "all":
        formats = list(supported)
    else:
        formats = [f.strip() for f in args.formats.split(",") if f.strip()]
        bad = [f for f in formats if f not in supported]
        if bad:
            raise ValueError(f"Formats not supported by {dc_info['profile']}: {bad}")

    machine = json.loads(args.machine.read_text(encoding="utf-8")) if args.machine else {}
    verilator_bin = machine.get("verilator", args.verilator)
    if not args.prepare_only and not args.rtl_only:
        for req in ("vcs", "dc_shell", "cell_models"):
            if req not in machine:
                raise ValueError(f"Full GLS/Power run requires '{req}' in --machine JSON")

    campaign = POWER / "runs" / args.run_id
    campaign.mkdir(parents=True, exist_ok=True)
    build_dir = campaign / "_build"
    build_dir.mkdir(parents=True, exist_ok=True)
    verify_dir = args.verify_run.resolve() if args.verify_run else (ROOT / dc_info["gate"]["verify_run"]).resolve()

    tb_rtl, timing_info = render_power_tb(
        template_path=POWER / "tb/dp_power_tb.sv.in",
        top=dc_info["top"],
        ratio=ratio,
        period_ns=dc_info["period_ns"],
        dut_parameters=dc_info["gate"]["parameters"],
    )
    tb_gate, _ = render_power_tb(
        template_path=POWER / "tb/dp_power_tb.sv.in",
        top=dc_info["top"],
        ratio=ratio,
        period_ns=dc_info["period_ns"],
        dut_parameters=None,  # Mapped Verilog netlist has no parameters
    )

    results: List[dict] = []
    for fmt in formats:
        native_k = profile_native_k(
            fmt, ratio["num_base_groups"], ratio["num_qe_groups"],
            ratio["num_q_groups"], ratio["num_e_groups"],
        )
        point_name = f"{dc_info['top']}__{fmt}"
        work_dir = campaign / point_name
        meta = export_power_vectors(
            dataset_dir=args.dataset_dir.resolve(),
            verify_run_dir=verify_dir,
            work_dir=work_dir,
            top=dc_info["top"],
            ratio=ratio,
            fmt=fmt,
        )
        (work_dir / "tb_rtl.sv").write_text(tb_rtl, encoding="utf-8")
        (work_dir / "tb_gate.sv").write_text(tb_gate, encoding="utf-8")

        if args.prepare_only:
            results.append({"top": dc_info["top"], "profile": dc_info["profile"], "format": fmt, "native_k": native_k, "status": "PREPARED"})
            print(f"PREPARED {point_name} (init={meta['init_count']}, workload=1024, win={timing_info['window_duration_fs']}fs)")
            continue

        run_rtl_reference_verilator(
            build_dir=build_dir,
            work_dir=work_dir,
            tb_text=tb_rtl,
            gate=dc_info["gate"],
            verilator_bin=verilator_bin,
            total_count=meta["total_count"],
            expected_duration_fs=timing_info["window_duration_fs"],
        )
        print(f"RTL_PASS {point_name} (checked={meta['total_count']}, 1024 matched dut_out.bin)")

        if args.rtl_only:
            results.append({"top": dc_info["top"], "profile": dc_info["profile"], "format": fmt, "native_k": native_k, "status": "RTL_PASS"})
            continue

        window = compile_and_run_vcs_gls(
            build_dir=build_dir,
            work_dir=work_dir,
            tb_text=tb_gate,
            dc_info=dc_info,
            machine=machine,
            total_count=meta["total_count"],
            expected_duration_fs=timing_info["window_duration_fs"],
        )
        print(f"GLS_SAIF_PASS {point_name} (duration_fs={window['duration_fs']})")
        res = run_power_compiler_and_audit(
            work_dir=work_dir,
            dc_info=dc_info,
            machine=machine,
            fmt=fmt,
            native_k=native_k,
            timing_info=timing_info,
            window=window,
        )
        results.append(res)
        print(f"POWER_PASS {point_name} dynamic={res['dynamic_mw']:.4f}mW static={res['static_mw']:.4f}mW total={res['total_mw']:.4f}mW pj/mac={res['pj_per_mac']:.5f}")

    write_campaign_summary(campaign, dc_info, results)
    # Remove disposable build caches after a clean run
    if not args.prepare_only and build_dir.is_dir():
        shutil.rmtree(build_dir)
    print(f"CAMPAIGN DONE: {campaign / 'README.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
