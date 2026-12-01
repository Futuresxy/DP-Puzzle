#!/usr/bin/env python3
"""Replay the RTL campaign on a mapped netlist using the selected cell models."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from rtl_gate import verify_export


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--machine", required=True, type=Path)
    args = parser.parse_args()
    run = args.run.resolve()
    summary = json.loads((run / "summary.json").read_text())
    if not summary["synthesis_valid"]:
        raise ValueError("Cannot validate an invalid synthesis")
    gate = verify_export(summary["export_id"], ROOT)
    evidence = ROOT / gate["verification"]
    machine = json.loads(args.machine.read_text())
    models = [machine["simulation_models"][name] for name in summary["technology"]["target_libraries"]]
    netlist = run / "netlist" / (gate["top"] + "_mapped.v")
    executable = run / "work/gate_sim.vvp"
    compile_cmd = ["iverilog", "-g2012", "-s", "dp_mul_compare_tb", "-DDUT=" + gate["top"],
                   "-o", str(executable), str(netlist), *models,
                   str(evidence.parent / "dp_mul_compare_tb.v")]
    sim_cmd = ["vvp", str(executable), "+VECTORS=" + str(evidence.parent / "vectors.txt")]
    for command, log in ((compile_cmd, "gate_compile.log"), (sim_cmd, "gate_simulation.log")):
        with (run / "logs" / log).open("w") as output:
            subprocess.run(command, check=True, stdout=output, stderr=subprocess.STDOUT)
    simulation = (run / "logs/gate_simulation.log").read_text()
    passed = f'PASS {gate["checked_vectors"]} vectors' in simulation.splitlines() and "FAIL" not in simulation
    version = subprocess.run(["iverilog", "-V"], capture_output=True, text=True).stdout.splitlines()[0]
    receipt = dict(status="passed" if passed else "failed", simulator=version,
                   checked_vectors=gate["checked_vectors"], rtl_verification=gate["verification"],
                   cell_models=[Path(model).name for model in models], timing="zero-delay, no SDF",
                   compile_command=compile_cmd, simulation_command=sim_cmd)
    (run / "gate_verification.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(run.name + ": " + ("PASS" if passed else "FAIL") + f' {gate["checked_vectors"]} gate-level vectors')
    return 0 if passed else 2


if __name__ == "__main__":
    sys.exit(main())
