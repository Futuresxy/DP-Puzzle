"""Frozen v2 evidence controls and stage timing classification."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "test")]
from dp_rtl_gate import verify_v2_dp_export
from dp_top_eval import snapshot


class DPGateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        shutil.copytree(ROOT / "src/verilog", self.root / "src/verilog")
        binding = patch.object(snapshot, "ROOT", self.root)
        binding.start()
        self.addCleanup(binding.stop)
        self.export, _ = snapshot.snapshot(diagnostic=True)
        self.receipt = self.root / "test/runs/dp_top_eval/fixture"
        self.receipt.mkdir(parents=True)
        proof = dict(all_int_exact=True, all_special_pass=True)
        results = {}
        for fmt in ("mxfp8_e4m3", "mxfp8_e5m2", "mxfp6_e3m2", "mxfp6_e2m3"):
            output = self.receipt / "outputs" / fmt / "dut_out.bin"
            output.parent.mkdir(parents=True)
            output.write_bytes(bytes(4096))
            results[fmt] = dict(protocol_pass=True, n_cases=1024, total_groups=8, dataset_groups=8,
                                k_elems=64, output_sha256=hashlib.sha256(output.read_bytes()).hexdigest())
        self.summary = dict(profile="q64", export_id=self.export.name, local_w=27, global_w=37,
                            all_protocol_pass=True, mpfr_verdict=proof, results=results)
        self.save_summary()
        meta = dict(simulator=dict(name="verilator", version="FIXTURE"), command=["fixture"],
                    rtl=dict(top="dp_top", export_id=self.export.name, local_w=27, global_w=37),
                    dataset=dict(max_cases=0, dir="dataset_power_multik_v1"))
        (self.receipt / "run_meta.json").write_text(json.dumps(meta))

    def save_summary(self):
        (self.receipt / "summary.json").write_text(json.dumps(self.summary))

    def verify(self):
        return verify_v2_dp_export(self.receipt, root=self.root)

    def test_complete_receipt_resolves_wrapper(self):
        result = self.verify()
        self.assertEqual(result["top"], "dp_top_q64")
        self.assertEqual(result["parameters"], {"LOCAL_W": 27, "GLOBAL_W": 37})

    def test_different_profile_rejected(self):
        with self.assertRaisesRegex(ValueError, "Profile mismatch"):
            verify_v2_dp_export(self.receipt, profile="e64", root=self.root)

    def test_missing_format_rejected(self):
        del self.summary["results"]["mxfp6_e2m3"]
        self.save_summary()
        with self.assertRaisesRegex(ValueError, "missing supported formats"):
            self.verify()

    def test_tampered_verilator_output_rejected(self):
        (self.receipt / "outputs/mxfp8_e4m3/dut_out.bin").write_bytes(b"A" * 4096)
        with self.assertRaisesRegex(ValueError, "output differs"):
            self.verify()

    def test_modified_hdl_source_rejected_for_fresh_dc(self):
        top = self.root / "src/verilog/top/dp_top.v"
        top.write_text(top.read_text() + "// changed\n")
        with self.assertRaisesRegex(ValueError, "source fingerprint mismatch"):
            self.verify()

    def test_injected_filelist_source_rejected(self):
        path = self.export / "files.f"
        path.write_text(path.read_text() + "src/extra.v\n")
        with self.assertRaisesRegex(ValueError, "files.f does not match"):
            self.verify()

    def test_missing_mpfr_proof_rejected(self):
        self.summary["mpfr_verdict"] = None
        self.save_summary()
        with self.assertRaisesRegex(ValueError, "MPFR"):
            self.verify()

    def test_stage_classification_preserves_top_and_lane_distinction(self):
        script='source {'+str(ROOT/'hw/dc_syn/templates/dp_stages.tcl')+'}\n'
        cases={'g_group_0__group_unit/g_lane_0__lane/operand_unpack_a/mantissa_q_reg[0][1]':'S1',
               'g_group_0__group_unit/g_lane_0__lane/products_q_reg[0]':'S2',
               'g_group_0__group_unit/g_lane_0__lane/leaves_q_reg[0]':'S3',
               'g_group_0__group_unit/g_lane_0__lane/out_sop_reg[0]':'S4',
               'g_group_0__group_unit/out_z_reg[0]':'S5',
               'leaves_q_reg[0]':'S6','sum_q_reg[0]':'S7','out_d_reg[0]':'S8', 'c_type_q_reg_6_':'S7', 'g_group_0__group_unit/type_q_reg_3__2_':'S4',
               'g_group_0__group_unit/g_lane_0__lane/a_mantissa_s1_q_reg[0]':'S1',
               'g_group_0__group_unit/g_lane_0__lane/pairs_s2_q_reg[0]':'S2',
               'g_group_0__group_unit/g_lane_0__lane/sop_s3_q_reg[0]':'S3',
               'g_group_0__group_unit/magnitude_s4_q_reg[0]':'S4'}
        for stage in range(1,9):
            cases[f'g_group_0__u_group/ff_s{stage-1}_s{stage}_payload/u_storage/out_q_reg[0]']=f'S{stage}'
        for name,stage in cases.items():
            script+='if {[dp_stage {'+name+'}] ne "'+stage+'"} {error "wrong stage"}\n'
        result=subprocess.run(['tclsh'],input=script,text=True,capture_output=True)
        self.assertEqual(result.stderr,'')


if __name__ == "__main__":
    unittest.main()
