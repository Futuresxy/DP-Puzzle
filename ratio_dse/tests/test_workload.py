"""同构层解析、K 补齐、联合预算及跨模型吞吐损失回归。"""
from collections import defaultdict
from contextlib import redirect_stderr, redirect_stdout
import csv
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from area_model.chip import Chip, number
from compute_model.generic_model import context_mode, load_block_config, template_prefill_work
from compute_model.workload import load_model, migration_maps, _resolve_precision
from dse.evaluate import eta_k, evaluate_model, hardware_table, minimax
from dse.run_operator_dse import main, parse_length

DENSE = ROOT / 'workloads/models/qwen3_32b.json'
MOE = ROOT / 'workloads/models/qwen3_30b_a3b.json'
RECIPES = ROOT / 'workloads/migrations/quantization_recipes.json'
CONFIG = json.loads((ROOT / 'configs/operator_dse.json').read_text())


def read_csv(path):
    with path.open(newline='') as stream:
        return list(csv.DictReader(stream))


def operators(path, length):
    config, generate = load_model(path)
    return {op['kernel']: op for op in generate(length, config)}


class WorkloadTest(unittest.TestCase):
    def test_dense_gqa_and_triangular_attention(self):
        ops = operators(DENSE, 17)
        self.assertEqual(len(ops), 9)
        self.assertNotIn('lm_head', ops)
        self.assertEqual(ops['attn.q_proj']['n'], 8192)
        self.assertEqual(ops['attn.k_proj']['n'], 1024)
        self.assertEqual(ops['attn.o_proj']['k'], 8192)
        self.assertEqual(ops['mlp.down']['k'], 25600)
        self.assertEqual(ops['mlp.up']['flops'], 2 * 64 * 17 * 5120 * 25600)
        for name, k in [('attn.qk', 128), ('attn.pv', 17)]:
            self.assertEqual(ops[name]['k'], k)
            self.assertEqual(ops[name]['flops'], 2 * 64 * 64 * 128 * (17 * 18 // 2))

    def test_router_is_per_token_and_down_reverses_dimensions(self):
        ops = operators(MOE, 17)
        self.assertEqual(len(ops), 10)
        self.assertNotIn('lm_head', ops)
        self.assertEqual(ops['moe.router']['flops'], 2 * 48 * 17 * 128 * 2048)
        self.assertEqual(ops['routed.gate']['m'], 17 * 8)
        self.assertEqual(ops['routed.up']['k'], 2048)
        self.assertEqual(ops['routed.down']['k'], 768)
        self.assertEqual(ops['routed.down']['flops'], 2 * 48 * 17 * 8 * 768 * 2048)

    def test_invalid_block(self):
        for section, field, value in [('attention', 'num_key_value_heads', 5),
                                      ('ffn', 'top_k', 129), ('ffn', 'top_k', 0),
                                      ('ffn', 'type', 'unknown'), ('ffn', 'moe_intermediate_size', 3.5)]:
            raw = json.loads(MOE.read_text())
            raw[section][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                load_block_config(raw)

    def test_limits_and_extension(self):
        config, generate = load_model(DENSE)
        for length in (0, -1, 131073):
            with self.assertRaises(ValueError):
                generate(length, config)
        self.assertEqual(context_mode(32768, config), 'native')
        self.assertEqual(context_mode(32769, config), 'YaRN')
        self.assertEqual(context_mode(131072, config), 'YaRN')
        self.assertEqual(parse_length('32k'), 32768)
        for invalid in (0, '1.5K', '4M', '-3', True):
            with self.assertRaises(ValueError):
                parse_length(invalid)

    def test_precision_inheritance(self):
        policies, monotonic = migration_maps(RECIPES)
        self.assertEqual(policies['Q0'], {})
        self.assertNotIn('attn_core', policies['Q1'])
        self.assertEqual(policies['Q3']['attn_proj'], 'FP8')
        self.assertEqual(policies['Q3']['ffn_routed'], 'FP4')
        self.assertNotIn('head_ctrl', policies['Q5'])
        self.assertEqual(_resolve_precision('FP4', 'FP8', monotonic), 'FP4')
        self.assertEqual(_resolve_precision('FP4', 'FP8', False), 'FP8')
        with self.assertRaises(ValueError):
            _resolve_precision('unknown', None, monotonic)

    def test_template_and_legacy_model(self):
        ops = operators(DENSE.with_name('deepseek_v41_simplified.json'), 1024)
        self.assertNotIn('lm_head', ops)
        self.assertEqual(ops['attn_swa_qkpv.pv']['k'], 128)
        self.assertEqual(ops['attn_global_qkpv.pv']['k'], 512)
        self.assertEqual(ops['index_full_qk']['n'], 512)
        self.assertNotIn('index_full_qk.pv', ops)
        self.assertEqual(operators(DENSE.with_name('qwen3_235b_a22b.json'), 1024)['routed.down']['k'], 1536)


class EvaluationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chip = Chip(ROOT / 'area_model/hardware/dp11_k_ext.csv', CONFIG)
        cls.hw = hardware_table(cls.chip, number('0.327'), number('0.65'))

    def test_active_cores_and_budget(self):
        self.assertEqual(self.chip.d, 256)
        self.assertEqual(len(self.hw), 33)
        self.assertEqual([(r['physical'], r['active']) for r in self.hw if r['ratio'] == '1:8:16'],
                         [(21, 21), (21, 13), (21, 18)])
        _, _, active = self.chip.hardware(number('0.327'), beta=number(1))
        self.assertEqual(active[self.chip.ratios.index('1:8:16'), 1], 10)
        for row in self.hw:
            self.assertLessEqual(row['core_power_w'], row['core_power_budget_w'])
            self.assertLessEqual(row['area_used_mm2'], row['area_budget_mm2'])
        with self.assertRaises(ValueError):
            hardware_table(self.chip, number('0'), number('0.65'))

    def test_alignment_boundary(self):
        for k, native, eta in [(128, 192, 2 / 3), (128, 128, 1), (512, 192, 512 / 576),
                               (128, 256, .5), (4097, 64, 4097 / 4160)]:
            self.assertAlmostEqual(eta_k(k, native), eta)
        with self.assertRaises(ValueError):
            eta_k(0, 16)

    def test_precision_proxy_and_k_halving(self):
        raw = json.loads(DENSE.read_text())
        raw.update(hidden_size=24, default_precisions={
            'attn.q_proj': 'FP16', 'attn.k_proj': 'FP32', 'attn.v_proj': 'TF32'})
        scores, mix, costs = evaluate_model(load_block_config(raw), template_prefill_work, [5],
                                            {'Q0': {}}, True, self.hw, '1:2:4')
        self.assertEqual(len(scores), 11)
        self.assertEqual(mix[0]['FP32_flops'], 2 * 5 * 1024 * 24 * 64)
        self.assertEqual(mix[0]['TF32_flops'], mix[0]['FP32_flops'])
        self.assertEqual(sum(mix[0][p + '_flops'] for p in ('BF16', 'FP16', 'FP32', 'TF32')),
                         scores[0]['flops'])
        for r in costs[:3]:
            self.assertEqual((r['power_mode'], r['active']), ('BF16', 36))
            if r['mode'] == 'FP16':
                self.assertEqual((r['k_native'], r['k_padded'], r['budget_tflops']), (16, 32, 294.912))
            else:
                self.assertEqual((r['k_native'], r['k_padded'], r['budget_tflops']), (8, 24, 147.456))

    def test_minimax_uses_worst_case_across_models(self):
        rows = [dict(model=m, ratio=r, context='1K', recipe='Q0', throughput_loss=loss)
                for m, losses in [('M1', [0, .2, .4]), ('M2', [.3, .2, 0])]
                for r, loss in zip('abc', losses)]
        self.assertEqual([r['ratio'] for r in minimax(rows)], ['b', 'a', 'c'])

    def test_all_cases_against_throughput_definition(self):
        with TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            out = Path(tmp)
            main(['--output', tmp])
            scores = read_csv(out / 'operator_scores.csv')
            costs = read_csv(out / 'operator_costs.csv')
            ranking = read_csv(out / 'minimax.csv')
            self.assertEqual(len(scores), 2 * 3 * 6 * 11)
            self.assertEqual(len(costs), 19 * 3 * 6 * 11)
            self.assertEqual(len(ranking), 11)
            self.assertFalse((out / 'hardware_screening.csv').exists())
            self.assertEqual(ranking[0]['ratio'], '1:4:8')
            self.assertAlmostEqual(float(ranking[0]['max_loss']), .28729012236)
            cases = defaultdict(list)
            for s in scores:
                cases[s['model'], s['context'], s['recipe']].append(s)
            self.assertEqual(len(cases), 36)
            for rows in cases.values():
                self.assertEqual({s['ratio'] for s in rows}, set(self.chip.ratios))
                best = max(float(s['workload_tflops']) for s in rows)
                base = next(s for s in rows if s['ratio'] == '1:2:4')
                for s in rows:
                    throughput = float(s['workload_tflops'])
                    self.assertAlmostEqual(float(s['throughput_loss']), 1 - throughput / best)
                    self.assertAlmostEqual(float(s['speedup_padded']), throughput / float(base['workload_tflops']))
                    self.assertLessEqual(float(s['avg_eta_k']), 1)
            self.assertTrue(all(r['mode'] == 'BF16' for r in costs if r['kernel'] == 'moe.router'))

    def test_custom_context_and_second_model_limit(self):
        with TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            out, custom = Path(tmp) / 'out', Path(tmp) / 'short.json'
            custom.write_text(json.dumps(dict(json.loads(MOE.read_text()), max_context=4097,
                                              native_context=4097)))
            args = ['--models', str(DENSE), str(custom), '--output', str(out)]
            with self.assertRaises(SystemExit):
                main(args + ['--lengths', '4098'])
            self.assertFalse(out.exists())
            main(args + ['--lengths', '4097', '--scenarios', 'Q5'])
            rows = read_csv(out / 'operator_costs.csv')
            pv = next(r for r in rows if r['kernel'] == 'attn.pv' and r['ratio'] == '1:2:4')
            self.assertEqual((int(pv['k']), int(pv['k_padded'])), (4097, 4160))


if __name__ == '__main__':
    unittest.main()
