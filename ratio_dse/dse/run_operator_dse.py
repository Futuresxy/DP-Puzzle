"""端到端算力配比 DSE 纯计算评估引擎（与绘图彻底解耦，零 matplotlib 依赖）。

完整两阶段计算流水线：
1. 硬件双约束与准入筛选（Hardware Model & Screening）：
   - 读取候选硬件 PPA（如 dp11_k_ext.csv）与芯片配置（N0, D, alpha, beta）；
   - 按等面积/等功耗公式求解物理核数 N_phys、激活核数 N_act 与三精度芯片有效算力 R_eff^p；
   - 按硬件准入门禁（BF16 >= 0.80x 且同族阶梯增益 >= 15%）自动筛选可行配比。
2. 算子级离散上下文联合评估（Workload Model & Operator-Level Evaluator）：
   - 解析统一算子级 JSON 模板（支持 dense / causal_attn / swa_attn / sparse_attn / linear_attn）；
   - 在离散 Prefill 上下文长度（4K / 32K / 128K）下结合 Q0–Q5 真实量化方案统计三精度负载；
   - 引入算子级 K 维对齐填充利用率 eta_K(K_o, K_native)，累加理想与对齐计算时延并输出加速比。

所有结果以结构化 JSON / CSV / Markdown 写入结果目录；出图由独立脚本 plot_operator_dse.py 完成。
"""

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from area_model.chip import Chip, MODES, number
from compute_model.workload import _resolve_precision, load_model, migration_maps

PREC_TO_IDX = {'BF16': 0, 'FP8': 1, 'FP4': 2}
DEFAULT_LENGTHS = (4096, 32768, 131072)
DEFAULT_RECIPES = ('Q0', 'Q1', 'Q2', 'Q3', 'Q4', 'Q5')


def eta_k(k_gemm: int, k_native: int) -> float:
    """计算 K 维度填充利用率（使用向上取整，保证 K_gemm < K_native 时分母为 1 * K_native）。"""
    if k_gemm <= 0 or k_native <= 0:
        raise ValueError(f'Invalid dimensions: k_gemm={k_gemm}, k_native={k_native}')
    tiles_k = (k_gemm + k_native - 1) // k_native
    return k_gemm / (tiles_k * k_native)


def format_ctx(seq_len: int) -> str:
    return f'{seq_len // 1024}K' if seq_len % 1024 == 0 else str(seq_len)


def _ratio_family(h_nat: int, q_nat: int, e_nat: int, b_h: int, b_q: int, b_e: int) -> str:
    """根据相对基线的扩展方向划分配比族：base / E_only / Q_only / QE_both。"""
    q_mul = q_nat / b_q
    e_mul = e_nat / b_e
    if q_mul == 1 and e_mul == 1:
        return 'base'
    if q_mul == 1 and e_mul > 1:
        return 'E_only'
    if q_mul > 1 and e_mul == 1:
        return 'Q_only'
    return 'QE_both'


def screen_hardware_ratios(chip: Chip, hw_rows, min_bf16_ratio: float, min_step_gain: float):
    """在硬件侧依据 BF16 保底阈值与同族阶梯有效算力增益，自动筛选进入第二阶段的配比。"""
    by_ratio = {r: {} for r in chip.ratios}
    for row in hw_rows:
        by_ratio[row['ratio']][row['mode']] = row

    base_r = chip.ratios[chip.base]
    b_tf = {m: by_ratio[base_r][m]['tflops'] for m in MODES}
    b_h, b_q, b_e = [int(v) for v in chip.native_k[chip.base]]

    families = {'E_only': [], 'Q_only': [], 'QE_both': []}
    for j, ratio in enumerate(chip.ratios):
        h_k, q_k, e_k = [int(v) for v in chip.native_k[j]]
        fam = _ratio_family(h_k, q_k, e_k, b_h, b_q, b_e)
        if fam in families:
            families[fam].append((q_k / b_q + e_k / b_e, j, ratio))

    screening = {
        base_r: {
            'ratio': base_r,
            'family': 'base',
            'bf16_gain': 1.0,
            'fp8_gain': 1.0,
            'fp4_gain': 1.0,
            'step_gain': 1.0,
            'passed': True,
            'reason': 'baseline',
        }
    }

    for fam, members in families.items():
        members.sort(key=lambda t: t[0])
        prev_q, prev_e = 1.0, 1.0
        for _, j, ratio in members:
            h_g = by_ratio[ratio]['BF16']['tflops'] / b_tf['BF16']
            q_g = by_ratio[ratio]['MXFP8']['tflops'] / b_tf['MXFP8']
            e_g = by_ratio[ratio]['MXFP4']['tflops'] / b_tf['MXFP4']

            if fam == 'E_only':
                step_g = (e_g - prev_e) / prev_e
            elif fam == 'Q_only':
                step_g = (q_g - prev_q) / prev_q
            else:
                step_g = max((q_g - prev_q) / prev_q, (e_g - prev_e) / prev_e)

            reasons = []
            if h_g < min_bf16_ratio:
                reasons.append(f'BF16 {h_g:.2f}x < {min_bf16_ratio:.2f}x')
            if step_g < min_step_gain:
                reasons.append(f'step gain {step_g * 100:.1f}% < {min_step_gain * 100:.0f}%')

            passed = len(reasons) == 0
            screening[ratio] = {
                'ratio': ratio,
                'family': fam,
                'bf16_gain': h_g,
                'fp8_gain': q_g,
                'fp4_gain': e_g,
                'step_gain': step_g,
                'passed': passed,
                'reason': 'passed' if passed else '; '.join(reasons),
            }
            if passed:
                prev_q, prev_e = q_g, e_g

    passed_indices = [j for j, r in enumerate(chip.ratios) if screening[r]['passed']]
    pruned_indices = [j for j, r in enumerate(chip.ratios) if not screening[r]['passed']]
    return screening, passed_indices, pruned_indices


def build_hardware_effective_rows(chip: Chip, hw_rows, screening):
    """汇总每个配比的物理核数、三精度激活核数、纯面积理想算力与双约束有效算力，供独立绘图与报表使用。"""
    by_ratio = {r: {} for r in chip.ratios}
    for row in hw_rows:
        by_ratio[row['ratio']][row['mode']] = row

    rows = []
    for j, ratio in enumerate(chip.ratios):
        h = by_ratio[ratio]['BF16']
        q = by_ratio[ratio]['MXFP8']
        e = by_ratio[ratio]['MXFP4']
        phys = int(h['physical'])
        sc = screening[ratio]
        rows.append({
            'ratio': ratio,
            'family': sc['family'],
            'physical': phys,
            'active_bf16': int(h['active']),
            'active_fp8': int(q['active']),
            'active_fp4': int(e['active']),
            'ideal_bf16_tf': phys * float(chip.rate[j, 0]) / 1e12,
            'ideal_fp8_tf': phys * float(chip.rate[j, 1]) / 1e12,
            'ideal_fp4_tf': phys * float(chip.rate[j, 2]) / 1e12,
            'eff_bf16_tf': float(h['tflops']),
            'eff_fp8_tf': float(q['tflops']),
            'eff_fp4_tf': float(e['tflops']),
            'bf16_gain': sc['bf16_gain'],
            'fp8_gain': sc['fp8_gain'],
            'fp4_gain': sc['fp4_gain'],
            'step_gain': sc['step_gain'],
            'passed': sc['passed'],
            'reason': sc['reason'],
        })
    return rows


def evaluate_model_at_lengths(chip, active_counts, selected_indices, model_path, recipes_path, lengths, recipe_ids):
    """在离散上下文长度与量化方案下，逐算子累加理想与 K-padded 计算时间。"""
    model, prefill_fn = load_model(model_path)
    stages, monotonic = migration_maps(recipes_path, recipe_ids)
    recipe_meta = {s['id']: s for s in json.loads(recipes_path.read_text())['scenarios']}

    effective_rates = active_counts * chip.rate
    sel_ratios = [chip.ratios[j] for j in selected_indices]
    base_pos = selected_indices.index(chip.base)

    score_rows, mix_rows, op_detail_rows = [], [], []

    for seq_len in lengths:
        ctx_label = format_ctx(seq_len)
        ops = prefill_fn(seq_len, config=model)

        for recipe_id in recipe_ids:
            mapping = stages[recipe_id]
            flops_by_prec = {'BF16': 0.0, 'FP8': 0.0, 'FP4': 0.0}
            flops_by_role = {'ffn': 0.0, 'attn_proj': 0.0, 'attn_core': 0.0, 'head_ctrl': 0.0}

            t_ideal = np.zeros(len(selected_indices), dtype=float)
            t_padded = np.zeros(len(selected_indices), dtype=float)
            kernel_agg = {}

            for op in ops:
                p_name = _resolve_precision(op['precision'], mapping.get(op['role']), monotonic)
                if p_name not in PREC_TO_IDX:
                    continue
                p_idx = PREC_TO_IDX[p_name]
                w = float(op['flops'])
                k_op = int(op['k'])

                flops_by_prec[p_name] += w
                role_bucket = 'ffn' if op['role'] in ('ffn', 'ffn_routed', 'ffn_shared') else op['role']
                flops_by_role[role_bucket] += w

                if op['kernel'] not in kernel_agg:
                    kernel_agg[op['kernel']] = {
                        'kernel': op['kernel'],
                        'role': op['role'],
                        'precision': p_name,
                        'k_gemm': k_op,
                        'flops': 0.0,
                    }
                kernel_agg[op['kernel']]['flops'] += w

                for idx_local, j in enumerate(selected_indices):
                    r_eff = effective_rates[j, p_idx]
                    k_nat = int(chip.native_k[j, p_idx])
                    ek = eta_k(k_op, k_nat)
                    t_ideal[idx_local] += w / r_eff
                    t_padded[idx_local] += w / (r_eff * ek)

            total_flops = sum(flops_by_prec.values())
            mix_rows.append({
                'model': model.name,
                'context': ctx_label,
                'seq_len': seq_len,
                'recipe': recipe_id,
                'label': recipe_meta[recipe_id].get('label', recipe_id),
                'total_tflops_work': total_flops / 1e12,
                'bf16_pct': 100.0 * flops_by_prec['BF16'] / total_flops,
                'fp8_pct': 100.0 * flops_by_prec['FP8'] / total_flops,
                'fp4_pct': 100.0 * flops_by_prec['FP4'] / total_flops,
                'ffn_pct': 100.0 * flops_by_role['ffn'] / total_flops,
                'attn_proj_pct': 100.0 * flops_by_role['attn_proj'] / total_flops,
                'attn_core_pct': 100.0 * flops_by_role['attn_core'] / total_flops,
                'head_ctrl_pct': 100.0 * flops_by_role['head_ctrl'] / total_flops,
            })

            base_ideal = t_ideal[base_pos]
            base_padded = t_padded[base_pos]
            for idx_local, ratio in enumerate(sel_ratios):
                eff_eta_k = t_ideal[idx_local] / t_padded[idx_local]
                sp_i = base_ideal / t_ideal[idx_local]
                sp_p = base_padded / t_padded[idx_local]
                score_rows.append({
                    'model': model.name,
                    'context': ctx_label,
                    'seq_len': seq_len,
                    'recipe': recipe_id,
                    'ratio': ratio,
                    'time_ideal_ms': t_ideal[idx_local] * 1e3,
                    'time_padded_ms': t_padded[idx_local] * 1e3,
                    'speedup_ideal': sp_i,
                    'speedup_padded': sp_p,
                    'avg_eta_k': eff_eta_k,
                    'delta_pct': 100.0 * (sp_p - sp_i) / sp_i,
                })

            if recipe_id == recipe_ids[-1]:
                for kinfo in kernel_agg.values():
                    p_idx = PREC_TO_IDX[kinfo['precision']]
                    row = {
                        'model': model.name,
                        'context': ctx_label,
                        'recipe': recipe_id,
                        'kernel': kinfo['kernel'],
                        'role': kinfo['role'],
                        'precision': kinfo['precision'],
                        'k_gemm': kinfo['k_gemm'],
                        'flops_pct': 100.0 * kinfo['flops'] / total_flops,
                    }
                    for j, ratio in zip(selected_indices, sel_ratios):
                        row[f'eta_{ratio}'] = eta_k(kinfo['k_gemm'], int(chip.native_k[j, p_idx]))
                    op_detail_rows.append(row)

    return model.name, score_rows, mix_rows, op_detail_rows


def save_csv(path: Path, rows):
    if not rows:
        return
    with path.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def write_markdown_report(out_path: Path, chip: Chip, hw_rows, screening, passed_indices, all_scores,
                          lengths, recipe_ids, alpha, beta, min_bf16, min_step):
    by_ratio = {r: {} for r in chip.ratios}
    for row in hw_rows:
        by_ratio[row['ratio']][row['mode']] = row
    base_r = chip.ratios[chip.base]

    lines = [
        '# Throughput-Ratio DSE Unified Report (Hardware Screening + Operator-Level Evaluation)',
        '',
        f'- **Baseline Chip**: `{base_r}` (`N0={chip.n0}` cores, `D={chip.d}` DP/core, `alpha={alpha}`, `beta={beta}`, equal area & power budget)',
        f'- **Stage-1 Hardware Screening Rules**: `BF16 >= {min_bf16:.2f}x` AND `same-family step gain >= {min_step * 100:.0f}%`',
        f'- **Stage-2 Context Lengths**: {", ".join(format_ctx(s) for s in lengths)} (single-batch compute-bound equivalence)',
        f'- **Deployed Quantization Recipes**: {", ".join(recipe_ids)}',
        '',
        f'## Stage 1: Hardware Effective Throughput & Automated Screening ({len(chip.ratios)} -> {len(passed_indices)})',
        '',
        '| Ratio | Family | Phys | Active (H/Q/E) | BF16 TF (Gain) | MXFP8 TF (Gain) | MXFP4 TF (Gain) | Step Gain | Status |',
        '|---|---|---:|---:|---:|---:|---:|---:|---|',
    ]
    for ratio in chip.ratios:
        sc = screening[ratio]
        h, q, e = by_ratio[ratio]['BF16'], by_ratio[ratio]['MXFP8'], by_ratio[ratio]['MXFP4']
        st_txt = '**Kept**' if sc['passed'] else f"Pruned ({sc['reason']})"
        step_txt = '-' if sc['family'] == 'base' else f"+{sc['step_gain'] * 100:.1f}%"
        lines.append(
            f"| `{ratio}` | {sc['family']} | {h['physical']} | {h['active']}/{q['active']}/{e['active']} | "
            f"{h['tflops']:.1f} ({sc['bf16_gain']:.2f}×) | {q['tflops']:.1f} ({sc['fp8_gain']:.2f}×) | "
            f"{e['tflops']:.1f} ({sc['fp4_gain']:.2f}×) | {step_txt} | {st_txt} |"
        )

    sel_ratios = [chip.ratios[j] for j in passed_indices]
    models = list(dict.fromkeys(r['model'] for r in all_scores))
    for model_name in models:
        lines.append('')
        lines.append(f'## Stage 2: {model_name}')
        lines.append('')
        lookup = {(r['context'], r['recipe'], r['ratio']): r for r in all_scores if r['model'] == model_name}
        for seq_len in lengths:
            ctx = format_ctx(seq_len)
            lines.append(f'### Context = {ctx}')
            lines.append('')
            lines.append('| Ratio | ' + ' | '.join(recipe_ids) + ' | Q5 avg $\\eta_K$ |')
            lines.append('|---|' + '|'.join(['---:'] * len(recipe_ids)) + '|---:|')
            for ratio in sel_ratios:
                cells = []
                for q in recipe_ids:
                    r = lookup[(ctx, q, ratio)]
                    sp_p, sp_i = r['speedup_padded'], r['speedup_ideal']
                    cells.append(f"**{sp_p:.2f}×** ({sp_i:.2f}×)" if abs(sp_p - sp_i) >= 0.015 else f"{sp_p:.2f}×")
                q5_eta = lookup[(ctx, recipe_ids[-1], ratio)]['avg_eta_k'] * 100.0
                lines.append(f"| `{ratio}` | " + ' | '.join(cells) + f" | {q5_eta:.1f}% |")
            lines.append('')

    out_path.write_text('\n'.join(lines) + '\n')


def _model_slug_and_label(model_name: str, model_path: Path):
    if 'Qwen3' in model_name:
        return 'qwen3_32b', 'Qwen3-32B (Full Attn)'
    if 'DeepSeek' in model_name:
        return 'deepseek_v41', 'DeepSeek-V4.1 (Sparse+SWA)'
    if 'Qwen4' in model_name:
        return 'qwen4_35b', 'Qwen4-35B (Linear+Sparse)'
    return model_path.stem.lower(), model_name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hardware', type=Path, default=ROOT / 'area_model/hardware/dp11_k_ext.csv')
    parser.add_argument('--recipes', type=Path, default=ROOT / 'workloads/migrations/quantization_recipes.json')
    parser.add_argument('--models', nargs='+', type=Path, default=[
        ROOT / 'workloads/models/qwen3_32b.json',
        ROOT / 'workloads/models/deepseek_v41_simplified.json',
    ])
    parser.add_argument('--lengths', nargs='+', type=int, default=list(DEFAULT_LENGTHS))
    parser.add_argument('--alpha', type=str, default='0.327')
    parser.add_argument('--beta', type=str, default='0.65')
    parser.add_argument('--min-bf16-ratio', type=float, default=0.80)
    parser.add_argument('--min-step-gain', type=float, default=0.15)
    parser.add_argument('--output', type=Path, default=ROOT / 'results/operator_dse_v2')
    args = parser.parse_args()

    out_dir = args.output.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    cfg = {
        'baseline': '1:2:4',
        'baseline_cores': 36,
        'core': {'arrays_per_core': 4, 'array_m': 8, 'array_n': 8},
    }
    chip = Chip(args.hardware, cfg)
    hw_rows, _, active = chip.hardware(number(args.alpha), number('1'), number('1'), number(args.beta))

    # Stage 1: Hardware Dual-Constraint & Automated Screening
    screening, passed_indices, pruned_indices = screen_hardware_ratios(
        chip, hw_rows, args.min_bf16_ratio, args.min_step_gain,
    )
    hw_effective_rows = build_hardware_effective_rows(chip, hw_rows, screening)

    # Stage 2: Operator-Level Evaluation on Screened Ratios
    all_scores, all_mix, all_ops, models_meta = [], [], [], []
    sel_ratios = [chip.ratios[j] for j in passed_indices]
    pruned_ratios = [chip.ratios[j] for j in pruned_indices]

    for model_path in args.models:
        model_name, scores, mix, ops = evaluate_model_at_lengths(
            chip, active, passed_indices, model_path, args.recipes, args.lengths, list(DEFAULT_RECIPES)
        )
        all_scores.extend(scores)
        all_mix.extend(mix)
        all_ops.extend(ops)
        slug, label = _model_slug_and_label(model_name, model_path)
        models_meta.append({'name': model_name, 'slug': slug, 'label': label, 'path': str(model_path)})

    # Persist structured computation outputs (consumed by standalone plot_operator_dse.py)
    run_meta = {
        'baseline': cfg['baseline'],
        'baseline_cores': cfg['baseline_cores'],
        'dp_per_core': chip.d,
        'alpha': args.alpha,
        'beta': args.beta,
        'min_bf16_ratio': args.min_bf16_ratio,
        'min_step_gain': args.min_step_gain,
        'lengths': list(args.lengths),
        'contexts': [format_ctx(s) for s in args.lengths],
        'recipes': list(DEFAULT_RECIPES),
        'passed_ratios': sel_ratios,
        'pruned_ratios': pruned_ratios,
        'models': models_meta,
    }
    (out_dir / 'run_meta.json').write_text(json.dumps(run_meta, indent=2, ensure_ascii=False) + '\n')
    save_csv(out_dir / 'hardware_effective.csv', hw_effective_rows)
    save_csv(out_dir / 'hardware_screening.csv', list(screening.values()))
    save_csv(out_dir / 'operator_scores.csv', all_scores)
    save_csv(out_dir / 'precision_mix.csv', all_mix)
    save_csv(out_dir / 'q5_operator_eta_k.csv', all_ops)
    write_markdown_report(
        out_dir / 'summary.md', chip, hw_rows, screening, passed_indices,
        all_scores, args.lengths, list(DEFAULT_RECIPES),
        args.alpha, args.beta, args.min_bf16_ratio, args.min_step_gain,
    )
    print(f'Done (compute only)! Kept {len(passed_indices)}/{len(chip.ratios)} ratios: {sel_ratios}')
    print(f'Results dir: {out_dir}')
    print(f'To plot DAC figures: python3 {HERE / "plot_operator_dse.py"} --result-dir {out_dir}')


if __name__ == '__main__':
    main()
