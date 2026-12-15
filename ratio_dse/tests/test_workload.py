"""Unit tests for the unified ratio_dse framework (hardware, workload, canonical migration, evaluation)."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from area_model.chip import Chip, number
from compute_model.workload import read_trace_histogram, work_inputs
from dse.evaluate import constrained_peak, evaluate_ratios


class UnifiedDseTest(unittest.TestCase):
    def test_trace_histogram_uses_inclusive_upper_edges(self):
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / 'trace.csv'
            trace.write_text('input_tokens,requests\n1024,3\n1025,1\n')
            total, weights = read_trace_histogram(trace, [512, 1024, 2048])

        self.assertEqual(total, 4)
        self.assertEqual(
            weights,
            [
                {'upper_tokens': 512, 'requests': 0, 'weight': 0, 'lower_tokens_exclusive': 0},
                {'upper_tokens': 1024, 'requests': 3, 'weight': 0.75, 'lower_tokens_exclusive': 512},
                {'upper_tokens': 2048, 'requests': 1, 'weight': 0.25, 'lower_tokens_exclusive': 1024},
            ],
        )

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
            work, _ = work_inputs(cfg, paths)
            self.assertEqual(work.shape, (4, 3))
            # P0 & P1 must keep routed_ffn at native FP4 (monotonic=True): 2048 FLOP/token.
            expected_fp4 = 2048 * (3 * 1024 + 2048) / 4
            self.assertEqual(work[0, 2], expected_fp4)
            self.assertEqual(work[1, 2], expected_fp4)

    def test_hardware_dark_silicon_and_evaluation_metrics(self):
        cfg = {'baseline': '1:2:4', 'baseline_cores': 36, 'core': {'arrays_per_core': 4, 'array_m': 8, 'array_n': 8}}
        chip = Chip(ROOT / 'area_model/hardware/dp11_k_ext.csv', cfg)
        self.assertEqual(chip.d, 256)
        hw, phys, act = chip.hardware(number('0.327'), number('1'), number('1'), number('1'))
        idx_1816 = chip.ratios.index('1:8:16')
        self.assertEqual(phys[idx_1816], 21)
        self.assertEqual(int(act[idx_1816, 1]), 10)  # beta=1.0: MXFP8 power-capped to 10 cores
        _, phys65, act65 = chip.hardware(number('0.327'), number('1'), number('1'), number('0.65'))
        self.assertEqual(phys65[idx_1816], 21)
        self.assertEqual(int(act65[idx_1816, 1]), 13)  # beta=0.65: MXFP8 power-capped to 13 cores
        self.assertEqual(int(act65[idx_1816, 2]), 18)  # beta=0.65: MXFP4 power-capped to 18 cores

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

    def test_unified_template_top_k_linear_attn_and_eta_k(self):
        from compute_model.generic_model import load_template_config, template_prefill_work
        from dse.run_operator_dse import eta_k

        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'unified.json'
            p.write_text(json.dumps({
                'arch': 'gemm_template',
                'model': 'Unified-Test',
                'max_context': 131072,
                'operators': [
                    {'name': 'moe_ffn', 'role': 'ffn', 'precision': 'FP8', 'layers': 2, 'formula': 'dense', 'top_k': 6, 'n': 2304, 'k': 5120, 'repeat': 3},
                    {'name': 'lin_attn', 'role': 'attn_core', 'precision': 'BF16', 'layers': 2, 'formula': 'linear_attn', 'heads': 16, 'head_dim': 128, 'chunk_size': 64},
                ],
            }))
            cfg = load_template_config(p)
            self.assertEqual(cfg.name, 'Unified-Test')
            ops = template_prefill_work(4096, cfg)
            # 1 dense op + 3 linear_attn ops (.intra_qk, .intra_pv, .state)
            self.assertEqual(len(ops), 4)
            self.assertEqual(ops[0]['m'], 4096 * 6)
            self.assertEqual([op['kernel'] for op in ops[1:]], ['lin_attn.intra_qk', 'lin_attn.intra_pv', 'lin_attn.state'])
            self.assertEqual(ops[1]['k'], 128)
            self.assertEqual(ops[2]['k'], 64)

        # Verify eta_k edge cases including K_gemm < K_native
        self.assertAlmostEqual(eta_k(128, 192), 128 / 192)
        self.assertAlmostEqual(eta_k(128, 128), 1.0)
        self.assertAlmostEqual(eta_k(512, 192), 512 / 576)


if __name__ == '__main__':
    unittest.main()
