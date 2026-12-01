#!/usr/bin/env python3
"""Synthesize one explicitly verified, clockless multiplier with one technology."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from rtl_gate import verify_export


def tcl(value):
    value = str(value)
    if any(char in value for char in "{}\n\r"):
        raise ValueError("Unsafe Tcl literal")
    return "{" + value + "}"


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-id", required=True)
    parser.add_argument("--technology", required=True, type=Path)
    parser.add_argument("--machine", required=True, type=Path)
    parser.add_argument("--batch-id", required=True)
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.batch_id):
        parser.error("Invalid batch ID")
    gate = verify_export(args.export_id, ROOT)
    if not args.export_id.startswith("Lab_mul_compare_"):
        parser.error("Only the verified combinational lab tops are supported")
    tech = json.loads(args.technology.read_text())
    machine = json.loads(args.machine.read_text())
    target_dbs = [machine["libraries"][name] for name in tech["target_libraries"]]
    for name, db in zip(tech["target_libraries"], target_dbs):
        if Path(db).name != name + ".db" or not Path(db).is_file():
            raise ValueError("Missing selected DB: " + name)
    node = tech["technology_id"].split("-")[0]
    flavor = gate["top"].removeprefix("dp_mul_compare_")
    run = LAB / "dc_runs" / args.batch_id / (node + "_" + flavor)
    run.mkdir(parents=True, exist_ok=False)
    for name in ("inputs", "reports", "netlist", "logs", "work/WORK", "work/alib"):
        (run / name).mkdir(parents=True)
    started = datetime.now(timezone.utc).isoformat()
    settings = dict(top=gate["top"], include_dirs=gate["include_dirs"],
                    rtl_sources=gate["sources"],
                    rtl_language="sverilog" if gate["source_language"] == "systemverilog" else "verilog",
                    rtl_defines=gate["defines"], target_dbs=target_dbs,
                    target_library_names=tech["target_libraries"],
                    operating_library=tech["operating_library"],
                    operating_condition=tech["operating_condition"], multi_vt=int("multi_vt" in tech))
    if "multi_vt" in tech:
        settings.update(tech["multi_vt"])
    (run / "inputs/resolved.tcl").write_text("".join(
        "set " + key + " " + ("[list " + " ".join(tcl(v) for v in value) + "]"
        if isinstance(value, list) else tcl(value)) + "\n" for key, value in settings.items()))
    write_json(run / "inputs/technology.json", tech)
    write_json(run / "inputs/gate.json", gate)
    write_json(run / "inputs/machine.local.json", machine)
    shutil.copy2(LAB / "synthesize.tcl", run / "inputs/synthesize.tcl")
    shutil.copy2(LAB / "dc_constraints.tcl", run / "inputs/dc_constraints.tcl")
    shell = 'set -e; source "$1"; exec "$2" -no_home_init -no_local_init -f inputs/synthesize.tcl'
    command = ["bash", "-c", shell, "mul-compare-dc", machine["setup_script"], machine["dc_shell"]]
    write_json(run / "state.json", dict(status="running", started_utc=started))
    print("Running " + str(run.relative_to(ROOT)), flush=True)
    with (run / "logs/dc.log").open("w") as output:
        result = subprocess.run(command, cwd=run, stdout=output, stderr=subprocess.STDOUT)
    log = (run / "logs/dc.log").read_text(errors="replace")
    errors = re.findall(r"^\s*(?:Error:|Fatal:|MUL_COMPARE_FAILED:).*$", log, re.M)
    completed = result.returncode == 0 and "MUL_COMPARE_SYNTHESIS_COMPLETE\n" in log and not errors
    # Recheck the exact RTL and verification evidence after tool execution.
    final_gate = verify_export(args.export_id, ROOT)
    completed = completed and final_gate == gate
    summary = dict(schema="mul_compare_dc_v1", batch_id=args.batch_id,
                   run_id=run.name, run_path=run.relative_to(ROOT).as_posix(),
                   started_utc=started, finished_utc=datetime.now(timezone.utc).isoformat(),
                   source_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                   export_id=args.export_id, rtl_fingerprint=gate["rtl_fingerprint"],
                   top=gate["top"], verification=gate["verification"], checked_vectors=gate["checked_vectors"],
                   technology=tech, tool_exit_code=result.returncode, errors=errors,
                   synthesis_valid=completed,
                   constraints=dict(combinational=True, max_delay_ns=1.0, input_transition_ns=0.10,
                                    output_load_pf=0.01, wire_load_model="ZeroWireload", clock=None,
                                    hierarchy="ungroup -all -flatten", max_area_target=0,
                                    compile=["compile_ultra", "optimize_netlist -area",
                                             "compile -incremental_mapping -only_design_rule"]))
    version = re.search(r"Version (\S+) for linux64", log)
    summary["dc_version"] = version[1] if version else None
    if completed:
        metrics = dict(line.split("\t", 1) for line in (run / "reports/metrics.tsv").read_text().splitlines())
        for key in ("area_um2", "delay_ns", "slack_ns"):
            summary[key] = float(metrics[key])
        for key in ("cell_count", "sequential_cells", "unmapped_cells", "hierarchy_cells", "clocks",
                    "unconstrained_outputs", "lvt_cells", "input_bits", "output_bits"):
            summary[key] = int(metrics[key])
        summary.update(startpoint=metrics["startpoint"], endpoint=metrics["endpoint"],
                       check_design_pass=metrics["design_check_pass"] == "1")
        summary["timing_pass"] = summary["slack_ns"] >= 0
        summary["lvt_percent"] = 100 * summary["lvt_cells"] / summary["cell_count"]
        summary["vt_pass"] = summary["lvt_percent"] <= tech.get("multi_vt", {}).get("max_lvt_percent", 100)
        constraints = (run / "reports/constraints.rpt").read_text()
        # Area=0 is an optimization target, not a pass/fail area budget.
        current_rule = None
        electrical_violations = 0
        for line in constraints.splitlines():
            heading = re.fullmatch(r"\s*((?:max|min)_\w+)\s*", line)
            if heading:
                current_rule = heading[1]
            if "VIOLATED" in line and current_rule in ("max_capacitance", "max_transition", "max_fanout"):
                electrical_violations += 1
        summary["electrical_violations"] = electrical_violations
        summary["electrical_pass"] = electrical_violations == 0
        summary["flow_pass"] = all(summary[key] for key in
                                   ("timing_pass", "vt_pass", "electrical_pass", "check_design_pass"))
    write_json(run / "summary.json", summary)
    write_json(run / "state.json", dict(status="completed" if completed else "failed",
                                        finished_utc=summary["finished_utc"]))
    print(json.dumps(summary, indent=2), flush=True)
    return (0 if summary["flow_pass"] else 3) if completed else 2


if __name__ == "__main__":
    sys.exit(main())
