#!/usr/bin/env python3
"""Offline end-to-end verification of the v2.0 DC + Power EDA framework (no dc_shell/vcs required)."""
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [
    str(ROOT / "scripts"),
    str(ROOT / "hw/dc_syn/scripts"),
    str(ROOT / "hw/power/scripts"),
]

from dp_rtl_gate import verify_v2_dp_export  # noqa: E402
from run_power_v2 import check_annotation_report, check_sim_output, parse_power_report_mw  # noqa: E402

VERIFY_ROOT = ROOT / "test/runs/dp_top_eval/power_multik_1202"
TECH_JSON = ROOT / "hw/dc_syn/configs/technologies/n12-base-lvt-tt-0p7v-85c.json"
CONSTR_1G = ROOT / "hw/dc_syn/constraints/dp-1000mhz.json"
CONSTR_141G = ROOT / "hw/dc_syn/constraints/dp-1410mhz.json"
RUN_DC = ROOT / "hw/dc_syn/scripts/run_dc.py"
RUN_POWER = ROOT / "hw/power/scripts/run_power_v2.py"


class TestV2EdaFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dp_v2_eda_test_"))
        self.dc_runs_to_clean = []
        self.power_runs_to_clean = []
        # Create dummy readable .db and executable dc_shell for offline DC check/prepare
        tech = json.loads(TECH_JSON.read_text(encoding="utf-8"))
        libs = {}
        for lib in tech["target_libraries"]:
            p = self.tmp / f"{lib}.db"
            p.write_bytes(b"DUMMY_DB")
            libs[lib] = str(p)
        fake_dc = self.tmp / "fake_dc_shell"
        fake_dc.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        fake_dc.chmod(fake_dc.stat().st_mode | stat.S_IXUSR)
        self.machine_json = self.tmp / "machine.json"
        self.machine_json.write_text(
            json.dumps({
                "schema_version": 1,
                "dc_shell": str(fake_dc),
                "setup_script": "",
                "libraries": libs,
            }),
            encoding="utf-8",
        )

    def tearDown(self):
        for d in self.dc_runs_to_clean + self.power_runs_to_clean:
            if d.exists():
                shutil.rmtree(d)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _prepare_dc(self, profile: str, top_name: str, constr: Path, tag: str) -> Path:
        run_id = f"dc_{top_name}_{tag}"
        run_dir = ROOT / "hw/dc_syn/runs" / run_id
        if run_dir.exists():
            shutil.rmtree(run_dir)
        self.dc_runs_to_clean.append(run_dir)
        cmd = [
            sys.executable, str(RUN_DC), "prepare",
            "--verify-run", str(VERIFY_ROOT / profile),
            "--profile", profile,
            "--technology", str(TECH_JSON),
            "--constraints", str(constr),
            "--machine", str(self.machine_json),
            "--run-id", run_id,
            "--purpose", f"offline v2 EDA test ({profile})",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, msg=f"DC prepare failed:\n{res.stdout}\n{res.stderr}")
        self.assertTrue((run_dir / "inputs/resolved.json").is_file())
        self.assertTrue((run_dir / "inputs/resolved.tcl").is_file())
        return run_dir

    def test_01_dc_prepare_and_power_rtl_replay_three_profiles(self):
        """End-to-end offline test: Base (1GHz), Base+Q hetero (1.41GHz), and Q64 no-HiF4 (1GHz)."""
        cases = [
            ("t8h16q32e64", "dp_top", CONSTR_1G, "12020001", "bf16,hif4", 512000000),
            ("t8h16q96e64", "dp_top_t8h16q96e64", CONSTR_141G, "12020002", "bf16,mxfp8_e4m3", 363120640),
            ("q64", "dp_top_q64", CONSTR_1G, "12020003", "mxfp8_e4m3", 512000000),
        ]
        for profile, top, constr, tag, fmts, expected_dur_fs in cases:
            dc_dir = self._prepare_dc(profile, top, constr, tag)
            resolved = json.loads((dc_dir / "inputs/resolved.json").read_text(encoding="utf-8"))
            self.assertEqual(resolved["gate"]["top"], top)
            self.assertEqual(resolved["gate"]["profile"], profile)
            self.assertEqual(resolved["gate"]["parameters"]["LOCAL_W"], 27)
            self.assertEqual(resolved["gate"]["parameters"]["GLOBAL_W"], 37)

            pwr_id = f"power_offline_test_{profile}_{tag}"
            pwr_dir = ROOT / "hw/power/runs" / pwr_id
            if pwr_dir.exists():
                shutil.rmtree(pwr_dir)
            self.power_runs_to_clean.append(pwr_dir)

            cmd = [
                sys.executable, str(RUN_POWER),
                "--dc-run", str(dc_dir),
                "--formats", fmts,
                "--run-id", pwr_id,
                "--rtl-only",
            ]
            res = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, msg=f"Power RTL replay failed for {profile}:\n{res.stdout}\n{res.stderr}")
            for fmt in fmts.split(","):
                pt_dir = pwr_dir / f"{top}__{fmt}"
                win = dict(line.split("=", 1) for line in (pt_dir / "rtl/window.txt").read_text().splitlines() if "=" in line)
                self.assertEqual(int(win["duration_fs"]), expected_dur_fs)
                self.assertTrue((pt_dir / "expected.txt").is_file())
                self.assertTrue((pwr_dir / "README.md").is_file())

    def test_02_power_report_parser_and_audit_rejections(self):
        """Verify unit-aware power parser, annotation 100% gate, and window/mismatch rejection."""
        rpt = """
Dynamic Power Units = 1mW    (derived from V,C,T units)
Leakage Power Units = 1nW

Total   1.2500e+00 mW   7.5000e-01 mW   5.0000e+04 nW   2.0500e+00 mW
"""
        pw = parse_power_report_mw(rpt)
        self.assertAlmostEqual(pw["internal_mw"], 1.25, places=6)
        self.assertAlmostEqual(pw["switching_mw"], 0.75, places=6)
        self.assertAlmostEqual(pw["dynamic_mw"], 2.00, places=6)
        self.assertAlmostEqual(pw["static_mw"], 0.05, places=6)
        self.assertAlmostEqual(pw["total_mw"], 2.05, places=6)

        good_annot = """
Nets   1234(100.00%)   0(0.00%)   0(0.00%)   1234
Ports   567(100.00%)   0(0.00%)   0(0.00%)    567
Pins   4321(100.00%)   0(0.00%)   0(0.00%)   4321
"""
        counts = check_annotation_report(good_annot)
        self.assertEqual(counts, {"Nets": 1234, "Ports": 567, "Pins": 4321})

        bad_annot = good_annot.replace("4321(100.00%)   0(0.00%)", "4320(99.98%)   1(0.02%)")
        with self.assertRaises(ValueError):
            check_annotation_report(bad_annot)

        # Negative fixture for check_sim_output (mismatched row)
        wdir = self.tmp / "sim_neg"
        sdir = wdir / "gate"
        sdir.mkdir(parents=True)
        (wdir / "expected.txt").write_text("00000000 0 0\n3f800000 0 1\n")
        (sdir / "results.txt").write_text("0 00000000 0 0\n1 3f800001 0 1\n")
        (sdir / "window.txt").write_text("start_fs=0\nend_fs=512000000\nduration_fs=512000000\n")
        (sdir / "simulation.log").write_text(
            "POWER_INIT_PASS checked=1\nPOWER_WINDOW_PASS duration_fs=512000000\n"
            "POWER_SIM_PASS accepted=2 checked=2 workload=1024 latency=8\n"
        )
        with self.assertRaises(ValueError):
            check_sim_output(wdir, sdir, 2, 512000000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
