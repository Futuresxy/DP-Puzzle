"""Unit tests for the unified ratio_dse framework (hardware, workload, canonical migration, evaluation)."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from area_model.chip import Chip, number
from compute_model.workload import work_inputs
from dse.evaluate import constrained_peak, evaluate_ratios


class UnifiedDseTest(unittest.TestCase):
    def test_gemm_template_and_monotonic_role_migration(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model_path = root / 'custom_model.json'
            model_path.write_text(json.dumps({
                'arch': 'gemm_template',
                'name': 'Custom-Test-MoE',
                'max_context': 8192,
                'operators': [
                    {'name': 'routed_ffn', 'role': 'ffn_routed', 'precision': 'FP4',  'layers': 2, 'formula': 'dense', 'n': 16, 'k': 32},
                    {'name': 'qkv_proj',   'role': 'attn_proj',  'precision': 'BF16', 'layers': 2, 'formula': 'dense', 'n': 16, 'k': 32},
                    {'name': 'core_attn',  'role': 'attn_core',  'precision': 'BF16', 'layers': 2, 'formula': 'swa_attn', 'heads': 2, 'head_dim': 16, 'window': 64},
                    {'name': 'lm_head',    'role': 'head_ctrl',  'precision': 'BF16', 'layers': 1, 'formula': 'fixed_dense', 'm': 1, 'n': 64, 'k': 32},
                ],
            }))
            trace_path = root / 'trace.csv'
            trace_path.write_text('input_tokens,requests\n500,3\n1500,1\n')
            paths = {
                'model': model_path,
                'trace': trace_path,
                'migrations': ROOT / 'workloads/migrations/migrations_canonical.json',
            }
            cfg = {'contexts': [1024, 2048], 'scenarios': ['P0', 'P1', 'P4', 'P5']}
            work, tables = work_inputs(cfg, paths, ['upper_edge'])
            # P1 must keep routed_ffn at native FP4 (monotonic=True) and head_ctrl at BF16
            by_stage = {(r['scenario'], r['kernel']): r['compute_precision'] for r in tables['scenario_operators']}
            self.assertEqual(by_stage[('P1', 'routed_ffn')], 'FP4')
            self.assertEqual(by_stage[('P1', 'qkv_proj')], 'FP8')
            self.assertEqual(by_stage[('P1', 'lm_head')], 'BF16')
            self.assertEqual(by_stage[('P5', 'core_attn')], 'FP4')
            self.assertEqual(by_stage[('P5', 'lm_head')], 'BF16')
            self.assertEqual(work['upper_edge'].shape, (4, 3))

    def test_hardware_dark_silicon_and_evaluation_metrics(self):
        cfg = {'baseline': '1:2:4', 'baseline_cores': 36, 'core': {'arrays_per_core': 4, 'array_m': 8, 'array_n': 8}}
        chip = Chip(ROOT / 'area_model/hardware/dp11_k_ext.csv', cfg)
        self.assertEqual(chip.d, 256)
        hw, phys, act = chip.hardware(number('0.327'), number('1'), number('1'), number('1'))
        idx_1816 = chip.ratios.index('1:8:16')
        self.assertEqual(phys[idx_1816], 21)
        self.assertEqual(int(act[idx_1816, 1]), 10)  # gamma=1.0: MXFP8 power-capped to 10 cores
        _, phys65, act65 = chip.hardware(number('0.327'), number('1'), number('1'), number('0.65'))
        self.assertEqual(phys65[idx_1816], 21)
        self.assertEqual(int(act65[idx_1816, 1]), 13)  # gamma=0.65: MXFP8 power-capped to 13 cores
        self.assertEqual(int(act65[idx_1816, 2]), 18)  # gamma=0.65: MXFP4 power-capped to 18 cores

        # Check Minimax Regret & Constrained Peak helper
        scores = [
            {'ratio': '1:2:4',  'scenario': 'P0', 'speedup': 1.00},
            {'ratio': '1:2:4',  'scenario': 'P5', 'speedup': 1.00},
            {'ratio': '1:4:8',  'scenario': 'P0', 'speedup': 0.95},
            {'ratio': '1:4:8',  'scenario': 'P5', 'speedup': 1.50},
            {'ratio': '1:2:16', 'scenario': 'P0', 'speedup': 0.72},
            {'ratio': '1:2:16', 'scenario': 'P5', 'speedup': 1.89},
        ]
        class DummyChip:
            ratios = ['1:2:4', '1:4:8', '1:2:16']
        _, metrics = evaluate_ratios(DummyChip(), scores, ['P0', 'P5'])
        self.assertEqual(constrained_peak(DummyChip.ratios, metrics, 0.90), '1:4:8')
        self.assertEqual(constrained_peak(DummyChip.ratios, metrics, 0.70), '1:2:16')


if __name__ == '__main__':
    unittest.main()
