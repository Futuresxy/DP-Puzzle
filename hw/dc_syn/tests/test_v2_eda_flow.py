"""Offline contract checks. Fixture netlists and reports are never run in EDA."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hw/power/scripts"))

import run_power_v2 as power
from v2_vectors import port_geometry, render_power_tb


class TestV2EdaFlow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.run = self.root / "hw/dc_syn/runs/dc_dp_top_12020001"
        (self.run / "inputs").mkdir(parents=True)
        (self.run / "netlist").mkdir()
        self.gate = dict(gate_mode="v2_dp_top_eval", top="dp_top", profile="t8h16q32e64",
                         verify_run="test/runs/dp_top_eval/fixture", top_mode="dp_top",
                         export_id="fixture", ratio={})
        self.resolved = dict(gate=self.gate, target_dbs=[],
                             constraints=dict(period_ns=1.0, clock_transition_ns=0.1))
        power.save_json(self.run / "inputs/resolved.json", self.resolved)
        for suffix in ("_mapped.v", ".sdc", ".ddc"):
            (self.run / "netlist" / f"dp_top{suffix}").write_text("fixture")
        self.summary = dict(synthesis_valid=True, flow_pass=True,
                            power_input_sha256=power.power_input_fingerprints(self.run, self.resolved))
        base = patch.object(power, "ROOT", self.root)
        verification = patch.object(power, "verify_v2_dp_export", return_value=self.gate)
        for mock in (base, verification):
            mock.start()
            self.addCleanup(mock.stop)

    def complete(self):
        power.save_json(self.run / "state.json", {"phase": "finished"})
        power.save_json(self.run / "summary.json", self.summary)

    def test_only_rtl_check_accepts_prepared_dc(self):
        power.load_dc_run(self.run, replay_only=True, allow_timing_fail=False)
        with self.assertRaises(FileNotFoundError):
            power.load_dc_run(self.run, replay_only=False, allow_timing_fail=False)

    def test_dc_netlist_must_match_original(self):
        self.complete()
        power.load_dc_run(self.run, replay_only=False, allow_timing_fail=False)
        (self.run / "netlist/dp_top_mapped.v").write_text("different fixture")
        with self.assertRaisesRegex(ValueError, "changed since synthesis"):
            power.load_dc_run(self.run, replay_only=False, allow_timing_fail=False)

    def test_fresh_workload_receipt_must_match_dc_design(self):
        receipt = Path("test/runs/dp_top_eval/fresh_workload")
        fresh_gate = dict(self.gate, verify_run=str(receipt), verification_sha256="fresh")
        with patch.object(power, "verify_v2_dp_export", return_value=fresh_gate) as verify:
            self.assertEqual(power.resolve_workload_gate(self.gate, receipt), fresh_gate)
            verify.assert_called_once_with(receipt, profile=self.gate["profile"], root=self.root,
                                           top_mode=self.gate["top_mode"], frozen_export=self.gate["export_id"])
        with patch.object(power, "verify_v2_dp_export", return_value=dict(fresh_gate, ratio={"num_base_groups": 8})):
            with self.assertRaisesRegex(ValueError, "does not match the DC design"):
                power.resolve_workload_gate(self.gate, receipt)

    def test_timing_diagnostic_cannot_waive_electrical_gate(self):
        self.summary.update(flow_pass=False, timing_status="FAIL",
                            electrical_violations=["max_capacitance"])
        self.complete()
        with self.assertRaisesRegex(ValueError, "electrical"):
            power.load_dc_run(self.run, replay_only=False, allow_timing_fail=True)

    def test_clock_window_and_three_port_geometries(self):
        template = ROOT / "hw/power/tb/dp_power_tb.sv.in"
        for top, ratio, period, window, has_hif4 in (
            ("dp_top", (4, 0, 0, 0), 1.0, 512000000, 1),
            ("dp_top_t8h16q96e64", (4, 0, 8, 0), 1 / 1.41, 363120640, 1),
            ("dp_top_q64", (0, 0, 8, 0), 1.0, 512000000, 0),
        ):
            groups = dict(zip(("num_base_groups", "num_qe_groups", "num_q_groups", "num_e_groups"), ratio))
            with self.subTest(top=top):
                text, timing = render_power_tb(template_path=template, top=top, ratio=groups, period_ns=period)
                geometry = port_geometry(top, groups)
                self.assertEqual(geometry["groups"], sum(ratio))
                self.assertEqual(geometry["has_hif4"], has_hif4)
                self.assertEqual(timing["window_duration_fs"], window)
                self.assertEqual(".in_hif4_e1_a" in text, bool(has_hif4))

    def test_power_annotation_and_simulation_mismatch(self):
        counts = dict(Nets=1234, Ports=567, Pins=4321)
        annotation = "\n".join(f"{kind} {count}(100.00%) 0(0.00%) 0(0.00%) {count}"
                               for kind, count in counts.items())
        self.assertEqual(power.check_annotation_report(annotation), counts)
        with self.assertRaisesRegex(ValueError, "not 100%"):
            power.check_annotation_report(annotation.replace("4321(100.00%)", "4320(99.98%)"))
        sim = self.root / "gate"
        sim.mkdir()
        (self.root / "expected.txt").write_text("00000000 0 0\n3f800000 0 1\n")
        (sim / "results.txt").write_text("0 00000000 0 0\n1 3f800001 0 1\n")
        (sim / "window.txt").write_text("start_fs=0\nend_fs=512000000\nduration_fs=512000000\nhalf_period_fs=500000\n")
        (sim / "simulation.log").write_text(
            "POWER_INIT_PASS checked=1\nPOWER_WINDOW_PASS duration_fs=512000000\n"
            "POWER_SIM_PASS accepted=2 checked=2 workload=1024 latency=8\n"
        )
        with self.assertRaisesRegex(ValueError, "Numerical mismatch"):
            power.check_sim_output(self.root, sim, 2, 512000000)


if __name__ == "__main__":
    unittest.main()
