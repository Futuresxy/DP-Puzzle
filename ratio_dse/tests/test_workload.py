"""保留同构层、映射和单模型输出的关键回归。"""
import csv
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from compute_model.generic_model import load_block_config, template_prefill_work
from compute_model.workload import load_model
from dse.evaluate import operator_cost
from dse.run_operator_dse import main

MODELS = ROOT / 'workloads/models'


def operators(name, length):
    config, generate = load_model(MODELS / f'{name}.json')
    return {op['kernel']: op for op in generate(length, config)}


class DseTest(unittest.TestCase):
    def test_dense_gqa(self):
        ops = operators('qwen3_32b', 17)
        self.assertNotIn('lm_head', ops)
        self.assertEqual(ops['attn.o_proj']['k'], 8192)
        self.assertEqual(ops['attn.k_proj']['n'], 1024)
        self.assertEqual(ops['mlp.down']['k'], 25600)
        self.assertEqual(ops['attn.pv']['k'], 17)
        self.assertEqual(ops['attn.qk']['flops'], 2 * 64 * 64 * 128 * (17 * 18 // 2))
        with self.assertRaises(ValueError):
            operators('qwen3_32b', 131073)

    def test_router_and_experts(self):
        ops = operators('qwen3_30b_a3b', 17)
        self.assertEqual(ops['moe.router']['flops'], 2 * 48 * 17 * 128 * 2048)
        self.assertEqual(ops['routed.up']['m'], 17 * 8)
        self.assertEqual(ops['routed.down']['k'], 768)

    def test_precision_and_padding(self):
        raw = json.loads((MODELS / 'qwen3_30b_a3b.json').read_text())
        raw['attention']['precisions'].update(qk='TF32', pv='FP16')
        raw['ffn']['precisions'].update(router='FP32', gate='FP4')
        ops = {o['kernel']: o for o in template_prefill_work(24, load_block_config(raw))}
        for name, mode in [('attn.qk', 'TF32'), ('attn.pv', 'FP16'), ('moe.router', 'FP32'), ('routed.gate', 'FP4')]:
            self.assertEqual(ops[name]['precision'], mode)
        hw = {'BF16': dict(active=36, k_native=16, tflops=100)}
        for mode, rate, k in [('FP16', 100, 32), ('FP32', 50, 24), ('TF32', 50, 24)]:
            cost = operator_cost(ops['attn.pv'], mode, hw)
            self.assertEqual((cost['budget_tflops'], cost['k_padded']), (rate, k))

    def test_selected_scenarios(self):
        with TemporaryDirectory() as tmp:
            main(['--models', str(MODELS / 'qwen3_30b_a3b.json'), '--lengths', '32K',
                  '--scenarios', 'Q5', 'Q1', '--output', tmp])
            with (Path(tmp) / 'precision_mix.csv').open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual([r['recipe'] for r in rows], ['Q5', 'Q1'])
            self.assertAlmostEqual(float(rows[1]['BF16_pct']), 70.371, places=3)
            with (Path(tmp) / 'operator_scores.csv').open() as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), 2 * 11)
            with (Path(tmp) / 'hardware_effective.csv').open() as stream:
                fp8 = next(r for r in csv.DictReader(stream) if r['ratio'] == '1:4:4' and r['mode'] == 'MXFP8')
            self.assertEqual((fp8['physical'], fp8['active']), ('31', '24'))
            for name in ('hardware.md', 'workload.md', 'summary.md'):
                self.assertTrue((Path(tmp) / name).is_file())
