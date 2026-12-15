"""端到端算力配比 DSE 评估框架（DAC 2027 论文作图规范版）。

完整两阶段流水线：
1. 硬件双约束与自动筛选（Hardware Model & Screening）：
   - 读取完整候选硬件 PPA（如 dp11_k_ext.csv）与芯片配置（N0, D, alpha, beta）；
   - 按等总面积/等总功耗公式求解物理核数 N_phys、激活核数 N_act 与芯片有效算力 R_ratio^p；
   - 按可配置硬件门禁（如 BF16 >= 0.80× 且同族步进有效增益 >= 15%）自动筛出可行配比。
2. 算子级离散上下文评估（Workload Model & Operator-Level Evaluator）：
   - 展开模型 JSON（transformer / gemm_template）在典型 Prefill 长度（4K / 32K / 128K）下的核心 GEMM；
   - 经 6 组真实已部署量化配方（Q0–Q5）单调映射精度；
   - 引入 K 维度硬件映射填充利用率 eta_K(K_o, K_native)，逐算子累加计算延时并输出报告与 DAC 规范矢量图。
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
from dse.figure_style import TEXT_WIDTH, configure as configure_dac_style

PREC_TO_IDX = {'BF16': 0, 'FP8': 1, 'FP4': 2}
DEFAULT_LENGTHS = (4096, 32768, 131072)
DEFAULT_RECIPES = ('Q0', 'Q1', 'Q2', 'Q3', 'Q4', 'Q5')

# 与 DAC 2027 论文统一的色板（色盲友好、印刷清晰）
C_BF16 = '#2c5d8a'
C_FP8 = '#d9822b'
C_FP4 = '#7d569e'

RATIO_STYLE = {
    '1:2:4':  {'color': '#7f8c8d', 'marker': 'o', 'ls': '--', 'lw': 1.35},
    '1:2:6':  {'color': '#5dade2', 'marker': 's', 'ls': '-',  'lw': 1.45},
    '1:2:8':  {'color': '#1b4f72', 'marker': '^', 'ls': '-',  'lw': 1.55},
    '1:2:12': {'color': '#0b2545', 'marker': 'D', 'ls': '-',  'lw': 1.65},
    '1:4:4':  {'color': '#d9822b', 'marker': 'v', 'ls': '-',  'lw': 1.45},
    '1:4:8':  {'color': '#b03a2e', 'marker': 'P', 'ls': '-',  'lw': 1.65},
}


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
    """在硬件侧依据 BF16 保底阈值与同族步进有效算力增益，自动筛选进入第二阶段的配比。"""
    by_ratio = {r: {} for r in chip.ratios}
    for row in hw_rows:
        by_ratio[row['ratio']][row['mode']] = row

    base_r = chip.ratios[chip.base]
    b_tf = {m: by_ratio[base_r][m]['tflops'] for m in MODES}
    b_h, b_q, b_e = [int(v) for v in chip.native_k[chip.base]]

    # 按扩展族分组并按扩展倍数排序，检查同族递进步进增益
    families = {'E_only': [], 'Q_only': [], 'QE_both': []}
    for j, ratio in enumerate(chip.ratios):
        h_k, q_k, e_k = [int(v) for v in chip.native_k[j]]
        fam = _ratio_family(h_k, q_k, e_k, b_h, b_q, b_e)
        if fam in families:
            families[fam].append((q_k / b_q + e_k / b_e, j, ratio))

    screening = {}
    screening[base_r] = {
        'ratio': base_r,
        'family': 'base',
        'bf16_gain': 1.0,
        'fp8_gain': 1.0,
        'fp4_gain': 1.0,
        'step_gain': 1.0,
        'passed': True,
        'reason': 'baseline',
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
                reasons.append(f'step gain {step_g*100:.1f}% < {min_step_gain*100:.0f}%')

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
                role_bucket = 'ffn' if op['role'] in ('ffn_routed', 'ffn_shared') else op['role']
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


def _save_fig(fig, stem_path: Path):
    """按 DAC 2027 规范同时输出矢量 PDF 与 300 DPI PNG。"""
    fig.savefig(stem_path.with_suffix('.pdf'), bbox_inches='tight')
    fig.savefig(stem_path.with_suffix('.png'), dpi=300, bbox_inches='tight')


def plot_hardware_screening_dac(chip, hw_rows, passed_indices, pruned_indices, min_bf16, min_step, stem_path: Path):
    """按 DAC 2027 风格绘制 (a) 物理/激活核数（暗硅）与 (b) 芯片有效算力及筛选边界。"""
    import matplotlib.pyplot as plt

    by_ratio = {r: {} for r in chip.ratios}
    for row in hw_rows:
        by_ratio[row['ratio']][row['mode']] = row
    base_r = chip.ratios[chip.base]
    b_h = by_ratio[base_r]['BF16']['tflops']
    b_q = by_ratio[base_r]['MXFP8']['tflops']
    b_e = by_ratio[base_r]['MXFP4']['tflops']

    order = passed_indices + pruned_indices
    n_pass = len(passed_indices)
    labels = [chip.ratios[j] for j in order]
    y = np.arange(len(order))

    fig, (ax_c, ax_t) = plt.subplots(
        1, 2, figsize=(TEXT_WIDTH * 1.48, 4.95), sharey=True,
        gridspec_kw={'width_ratios': [1.0, 1.58], 'wspace': 0.08},
    )

    if pruned_indices:
        split_y = n_pass - 0.5
        for ax in (ax_c, ax_t):
            ax.axhline(split_y, color='#555555', linestyle='--', linewidth=0.85, zorder=4)
            ax.axhspan(split_y, len(order) - 0.5, color='#eef1f4', alpha=0.65, zorder=0)

    # Panel (a): Physical cores bar + Active cores markers (dark silicon drop lines)
    for pos, j in enumerate(order):
        r = chip.ratios[j]
        alpha_v = 1.0 if pos < n_pass else 0.58
        phys = by_ratio[r]['BF16']['physical']
        act_h = by_ratio[r]['BF16']['active']
        act_q = by_ratio[r]['MXFP8']['active']
        act_e = by_ratio[r]['MXFP4']['active']

        ax_c.barh(pos, phys, height=0.58, color='#dce6f0', edgecolor='#7f95ab',
                  linewidth=0.6, alpha=alpha_v, zorder=1, label='Physical' if pos == 0 else None)
        if act_q < phys:
            ax_c.plot([act_q, phys], [pos, pos], color=C_FP8, ls=':', lw=0.95, alpha=alpha_v, zorder=2)
        if act_e < phys:
            ax_c.plot([act_e, phys], [pos + 0.14, pos + 0.14], color=C_FP4, ls=':', lw=0.95, alpha=alpha_v, zorder=2)

        ax_c.scatter(act_h, pos - 0.14, color=C_BF16, marker='o', s=24, alpha=alpha_v, zorder=3,
                     label='BF16' if pos == 0 else None)
        ax_c.scatter(act_q, pos, color=C_FP8, marker='s', s=24, alpha=alpha_v, zorder=3,
                     label='MXFP8' if pos == 0 else None)
        ax_c.scatter(act_e, pos + 0.14, color=C_FP4, marker='^', s=26, alpha=alpha_v, zorder=3,
                     label='MXFP4' if pos == 0 else None)

    ax_c.set_yticks(y)
    ax_c.set_yticklabels(labels)
    ax_c.invert_yaxis()
    ax_c.set_xlim(0, chip.n0 + 2.5)
    ax_c.set_xlabel('Core count')
    ax_c.set_title('(a)', pad=6)
    ax_c.grid(True, axis='x', linestyle=':', alpha=0.45, linewidth=0.5)
    ax_c.legend(loc='lower right', frameon=True, framealpha=0.92, fontsize=8.2, handletextpad=0.3)

    # Panel (b): Effective throughput vs 1:2:4 (solid = power-capped, light = area-only ideal)
    from matplotlib.patches import Patch
    bar_h = 0.255
    for pos, j in enumerate(order):
        r = chip.ratios[j]
        alpha_v = 1.0 if pos < n_pass else 0.58
        phys = by_ratio[r]['BF16']['physical']
        ideal_h = (phys * chip.rate[j, 0] / 1e12) / b_h
        ideal_q = (phys * chip.rate[j, 1] / 1e12) / b_q
        ideal_e = (phys * chip.rate[j, 2] / 1e12) / b_e
        cap_h = by_ratio[r]['BF16']['tflops'] / b_h
        cap_q = by_ratio[r]['MXFP8']['tflops'] / b_q
        cap_e = by_ratio[r]['MXFP4']['tflops'] / b_e

        for off, ideal_v, cap_v, col, lbl in (
            (-bar_h, ideal_h, cap_h, C_BF16, f'BF16 (base {b_h:.0f} TF)'),
            (0.0,    ideal_q, cap_q, C_FP8,  f'MXFP8 (base {b_q:.0f} TF)'),
            (bar_h,  ideal_e, cap_e, C_FP4,  f'MXFP4 (base {b_e:.0f} TF)'),
        ):
            if ideal_v > cap_v + 0.005:
                ax_t.barh(pos + off, ideal_v, height=bar_h * 0.90, color=col, alpha=0.22 * alpha_v,
                          edgecolor='none', zorder=1)
            ax_t.barh(pos + off, cap_v, height=bar_h * 0.90, color=col, alpha=alpha_v,
                      edgecolor='none', zorder=2, label=lbl if pos == 0 else None)

        # 三精度全部清晰标注实得倍率（受功耗限核时括号注面积理想值）
        h_txt = f'{cap_h:.2f}x ({ideal_h:.2f}x)' if ideal_h > cap_h + 0.02 else f'{cap_h:.2f}x'
        q_txt = f'{cap_q:.2f}x ({ideal_q:.2f}x)' if ideal_q > cap_q + 0.02 else f'{cap_q:.2f}x'
        e_txt = f'{cap_e:.2f}x ({ideal_e:.2f}x)' if ideal_e > cap_e + 0.02 else f'{cap_e:.2f}x'
        ax_t.text(max(cap_h, ideal_h) + 0.04, pos - bar_h, h_txt, va='center', fontsize=6.9, color=C_BF16, alpha=alpha_v)
        ax_t.text(max(cap_q, ideal_q) + 0.04, pos,         q_txt, va='center', fontsize=6.9, color=C_FP8,  alpha=alpha_v)
        ax_t.text(max(cap_e, ideal_e) + 0.04, pos + bar_h, e_txt, va='center', fontsize=6.9, color=C_FP4,  alpha=alpha_v)

    ax_t.axvline(1.0, color='#555555', linestyle='--', linewidth=0.75, zorder=3)
    ax_t.set_xlim(0, 3.65)
    ax_t.set_xlabel(r'Effective throughput vs 1:2:4 ($\times$)')
    ax_t.set_title('(b)', pad=6)
    ax_t.grid(True, axis='x', linestyle=':', alpha=0.45, linewidth=0.5)
    handles, leg_labels = ax_t.get_legend_handles_labels()
    handles.append(Patch(facecolor='#888888', alpha=0.22, edgecolor='none'))
    leg_labels.append('Area-only ideal (no power cap)')
    ax_t.legend(handles, leg_labels, loc='upper right', frameon=True, framealpha=0.92, fontsize=7.8)

    fig.tight_layout()
    _save_fig(fig, stem_path)
    plt.close(fig)


def _draw_alluvial_panel_dac(ax, mix_rows_ctx, recipe_ids, panel_tag, badge_text):
    """DAC 2027 风格单子图：只保留 (a)/(b) 编号，角标标明上下文与 Attn Core 占比。"""
    by_q = {r['recipe']: r for r in mix_rows_ctx}
    x = np.arange(len(recipe_ids))
    bar_w = 0.56

    h_vals = np.array([by_q[q]['bf16_pct'] for q in recipe_ids])
    q_vals = np.array([by_q[q]['fp8_pct'] for q in recipe_ids])
    e_vals = np.array([by_q[q]['fp4_pct'] for q in recipe_ids])

    for i in range(len(recipe_ids) - 1):
        x0, x1 = x[i] + bar_w / 2, x[i + 1] - bar_w / 2
        ax.fill([x0, x1, x1, x0], [0, 0, h_vals[i + 1], h_vals[i]], color=C_BF16, alpha=0.14, lw=0)
        ax.fill([x0, x1, x1, x0],
                [h_vals[i], h_vals[i + 1], h_vals[i + 1] + q_vals[i + 1], h_vals[i] + q_vals[i]],
                color=C_FP8, alpha=0.16, lw=0)
        ax.fill([x0, x1, x1, x0],
                [h_vals[i] + q_vals[i], h_vals[i + 1] + q_vals[i + 1], 100.0, 100.0],
                color=C_FP4, alpha=0.16, lw=0)

    ax.bar(x, h_vals, width=bar_w, color=C_BF16, edgecolor='white', linewidth=0.5, label=r'BF16 ($H$)')
    ax.bar(x, q_vals, bottom=h_vals, width=bar_w, color=C_FP8, edgecolor='white', linewidth=0.5, label=r'MXFP8 ($Q$)')
    ax.bar(x, e_vals, bottom=h_vals + q_vals, width=bar_w, color=C_FP4, edgecolor='white', linewidth=0.5, label=r'MXFP4 ($E$)')

    for i in range(len(recipe_ids)):
        for val, base in ((h_vals[i], 0.0), (q_vals[i], h_vals[i]), (e_vals[i], h_vals[i] + q_vals[i])):
            if val >= 8.5:
                txt = r'100\%' if val > 99.5 else f'{val:.1f}\\%'
                ax.text(x[i], base + val / 2, txt, ha='center', va='center',
                        fontsize=7.6, color='white')

    ax.set_title(f'{panel_tag} {badge_text}', pad=5, fontsize=9.6)
    ax.set_xticks(x)
    ax.set_xticklabels(recipe_ids, fontsize=9.0)
    ax.set_ylim(0, 104)
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.grid(True, axis='y', linestyle=':', alpha=0.35, linewidth=0.5)


def plot_precision_mix_combined_dac(models_info, lengths, recipe_ids, mix_rows, stem_path: Path):
    """DAC 2027 风格 2×3 双模型多精度计算量占比图（无整图大标题，仅编号+简洁角标）。"""
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(len(models_info), len(lengths), figsize=(TEXT_WIDTH * 1.48, 4.95), sharey=True)
    panel_tags = [['(a)', '(b)', '(c)'], ['(d)', '(e)', '(f)']]

    for row_idx, (model_name, short_label) in enumerate(models_info):
        tag = 'Qwen3-32B' if 'Qwen3' in model_name else 'DeepSeek-V4.1'
        for col_idx, seq_len in enumerate(lengths):
            ax = axes[row_idx, col_idx]
            ctx = format_ctx(seq_len)
            sub = [r for r in mix_rows if r['model'] == model_name and r['context'] == ctx]
            attn_pct = sub[0]['attn_core_pct']
            _draw_alluvial_panel_dac(
                ax, sub, recipe_ids, panel_tags[row_idx][col_idx],
                f'{tag} {ctx} (Attn {attn_pct:.1f}\\%)',
            )
            if row_idx == len(models_info) - 1:
                ax.set_xlabel('Quantization recipe', fontsize=9.5)
            if col_idx == 0:
                ax.set_ylabel(r'GEMM FLOPs share (\%)', fontsize=9.5)

    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc='upper center', ncol=3, frameon=False,
               fontsize=9.5, bbox_to_anchor=(0.5, 1.02))
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    fig.subplots_adjust(wspace=0.10, hspace=0.32)
    _save_fig(fig, stem_path)
    plt.close(fig)


def plot_speedup_by_context_dac(model_name, ratios, lengths, recipe_ids, score_rows, stem_path: Path):
    """DAC 2027 风格 1×3 算子级加速比曲线图（含 K-padding 折损对照）。"""
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, len(lengths), figsize=(TEXT_WIDTH * 1.48, 3.15), sharey=True)
    if len(lengths) == 1:
        axes = [axes]

    lookup = {(r['context'], r['recipe'], r['ratio']): r for r in score_rows}
    x = np.arange(len(recipe_ids))
    panel_tags = ['(a)', '(b)', '(c)']

    for idx, (ax, seq_len) in enumerate(zip(axes, lengths)):
        ctx = format_ctx(seq_len)
        for ratio in ratios:
            st = RATIO_STYLE.get(ratio, {'color': '#333333', 'marker': 'o', 'ls': '-', 'lw': 1.4})
            y_pad = [lookup[(ctx, q, ratio)]['speedup_padded'] for q in recipe_ids]
            y_ideal = [lookup[(ctx, q, ratio)]['speedup_ideal'] for q in recipe_ids]
            ax.plot(x, y_pad, label=ratio, color=st['color'], marker=st['marker'],
                    linestyle=st['ls'], linewidth=st['lw'], markersize=4.2)
            if ratio in ('1:2:12', '1:2:6'):
                ax.plot(x, y_ideal, color=st['color'], linestyle=':', linewidth=0.95, alpha=0.55)

        ax.axhline(1.0, color='#888888', linestyle='--', linewidth=0.75, alpha=0.75)
        ax.set_title(f'{panel_tags[idx]} Prefill {ctx}', pad=5, fontsize=9.8)
        ax.set_xticks(x)
        ax.set_xticklabels(recipe_ids, fontsize=9.0)
        ax.set_xlabel('Quantization recipe', fontsize=9.5)
        ax.grid(True, linestyle=':', alpha=0.4, linewidth=0.5)

        q_last = recipe_ids[-1]
        end_vals = sorted([(lookup[(ctx, q_last, r)]['speedup_padded'], r) for r in ratios])
        placed_y = []
        for val, ratio in end_vals:
            y_txt = val
            for py in placed_y:
                if abs(y_txt - py) < 0.115:
                    y_txt = py + 0.115
            placed_y.append(y_txt)
            st = RATIO_STYLE.get(ratio, {'color': '#333333'})
            ax.text(len(recipe_ids) - 0.85, y_txt, f'{ratio} ({val:.2f}x)',
                    fontsize=7.3, color=st['color'], va='center')
        ax.set_xlim(-0.2, len(recipe_ids) + 1.05)

    axes[0].set_ylabel(r'Speedup vs 1:2:4 ($\times$)', fontsize=9.5)
    axes[0].legend(loc='upper left', fontsize=7.6, frameon=True, framealpha=0.92, ncol=2, columnspacing=0.8)
    fig.tight_layout()
    fig.subplots_adjust(wspace=0.08)
    _save_fig(fig, stem_path)
    plt.close(fig)


def save_csv(path, rows):
    if not rows:
        return
    with path.open('w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def write_markdown_report(out_path, chip, hw_rows, screening, passed_indices, all_scores, all_mix, all_ops,
                          lengths, recipe_ids, alpha, beta, min_bf16, min_step):
    by_ratio = {r: {} for r in chip.ratios}
    for row in hw_rows:
        by_ratio[row['ratio']][row['mode']] = row
    base_r = chip.ratios[chip.base]

    lines = [
        '# Throughput-Ratio DSE Unified Report (Hardware Screening + Operator-Level Evaluation)',
        '',
        f'- **Baseline Chip**: `{base_r}` (`N0={chip.n0}` cores, `D={chip.d}` DP/core, `alpha={alpha}`, `beta={beta}`, equal area & power budget)',
        f'- **Stage-1 Hardware Screening Rules**: `BF16 >= {min_bf16:.2f}x` AND `same-family step gain >= {min_step*100:.0f}%`',
        f'- **Stage-2 Context Lengths**: {", ".join(format_ctx(s) for s in lengths)} (single-batch compute-bound equivalence)',
        f'- **Deployed Quantization Recipes**: {", ".join(recipe_ids)}',
        '',
        '## Stage 1: Hardware Effective Throughput & Automated Screening (11 -> ' + str(len(passed_indices)) + ')',
        '',
        '| Ratio | Family | Phys | Active (H/Q/E) | BF16 TF (Gain) | MXFP8 TF (Gain) | MXFP4 TF (Gain) | Step Gain | Status |',
        '|---|---|---:|---:|---:|---:|---:|---:|---|',
    ]
    for ratio in chip.ratios:
        sc = screening[ratio]
        h, q, e = by_ratio[ratio]['BF16'], by_ratio[ratio]['MXFP8'], by_ratio[ratio]['MXFP4']
        st_txt = '**Kept**' if sc['passed'] else f"Pruned ({sc['reason']})"
        step_txt = '-' if sc['family'] == 'base' else f"+{sc['step_gain']*100:.1f}%"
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
    configure_dac_style(out_dir / '.mplcache')

    cfg = {
        'baseline': '1:2:4',
        'baseline_cores': 36,
        'core': {'arrays_per_core': 4, 'array_m': 8, 'array_n': 8},
    }
    chip = Chip(args.hardware, cfg)
    hw_rows, physical, active = chip.hardware(number(args.alpha), number('1'), number('1'), number(args.beta))

    # Stage 1: Automated Hardware Screening
    screening, passed_indices, pruned_indices = screen_hardware_ratios(
        chip, hw_rows, args.min_bf16_ratio, args.min_step_gain,
    )
    plot_hardware_screening_dac(
        chip, hw_rows, passed_indices, pruned_indices,
        args.min_bf16_ratio, args.min_step_gain,
        out_dir / 'hardware_11to6_screening',
    )

    # Stage 2: Operator-Level Evaluation on Passed Ratios
    all_scores, all_mix, all_ops, models_info = [], [], [], []
    sel_ratios = [chip.ratios[j] for j in passed_indices]
    for model_path in args.models:
        model_name, scores, mix, ops = evaluate_model_at_lengths(
            chip, active, passed_indices, model_path, args.recipes, args.lengths, list(DEFAULT_RECIPES)
        )
        all_scores.extend(scores)
        all_mix.extend(mix)
        all_ops.extend(ops)
        slug = 'qwen3_32b' if 'Qwen3' in model_name else 'deepseek_v41'
        short_label = 'Qwen3-32B (Full Attn)' if 'Qwen3' in model_name else 'DeepSeek-V4.1 (Sparse+SWA)'
        models_info.append((model_name, short_label))
        plot_speedup_by_context_dac(
            model_name, sel_ratios, args.lengths, list(DEFAULT_RECIPES),
            scores, out_dir / f'{slug}_speedup_by_context',
        )

    plot_precision_mix_combined_dac(
        models_info, args.lengths, list(DEFAULT_RECIPES),
        all_mix, out_dir / 'both_models_precision_mix_2x3',
    )
    save_csv(out_dir / 'hardware_screening.csv', list(screening.values()))
    save_csv(out_dir / 'operator_scores.csv', all_scores)
    save_csv(out_dir / 'precision_mix.csv', all_mix)
    save_csv(out_dir / 'q5_operator_eta_k.csv', all_ops)
    write_markdown_report(
        out_dir / 'summary.md', chip, hw_rows, screening, passed_indices,
        all_scores, all_mix, all_ops, args.lengths, list(DEFAULT_RECIPES),
        args.alpha, args.beta, args.min_bf16_ratio, args.min_step_gain,
    )
    print(f'Done! Kept {len(passed_indices)}/{len(chip.ratios)} ratios: {sel_ratios}')
    print(f'Report: {out_dir / "summary.md"}')


if __name__ == '__main__':
    main()
