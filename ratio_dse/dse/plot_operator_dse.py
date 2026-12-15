"""独立 DAC 2027 风格绘图脚本（只读取 run_operator_dse.py 产出的结构化 JSON/CSV，零 DSE 计算）。

用法：
    python3 ratio_dse/dse/plot_operator_dse.py --result-dir ratio_dse/results/operator_dse_v2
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

from dse.figure_style import TEXT_WIDTH, configure as configure_dac_style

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


def _read_csv(path: Path):
    with path.open(newline='') as f:
        return list(csv.DictReader(f))


def _save_fig(fig, stem_path: Path):
    """按 DAC 2027 规范同时输出矢量 PDF 与 300 DPI PNG。"""
    fig.savefig(stem_path.with_suffix('.pdf'), bbox_inches='tight')
    fig.savefig(stem_path.with_suffix('.png'), dpi=300, bbox_inches='tight')


def plot_hardware_screening_dac(meta, hw_eff_rows, stem_path: Path):
    """按 DAC 2027 风格绘制 (a) 物理/激活核数（暗硅）与 (b) 芯片有效算力对比。"""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    by_ratio = {row['ratio']: row for row in hw_eff_rows}
    base_r = meta['baseline']
    b_h = float(by_ratio[base_r]['eff_bf16_tf'])
    b_q = float(by_ratio[base_r]['eff_fp8_tf'])
    b_e = float(by_ratio[base_r]['eff_fp4_tf'])

    passed = meta['passed_ratios']
    pruned = meta['pruned_ratios']
    order = passed + pruned
    n_pass = len(passed)
    y = np.arange(len(order))

    fig, (ax_c, ax_t) = plt.subplots(
        1, 2, figsize=(TEXT_WIDTH * 1.48, 4.95), sharey=True,
        gridspec_kw={'width_ratios': [1.0, 1.58], 'wspace': 0.08},
    )

    if pruned:
        split_y = n_pass - 0.5
        for ax in (ax_c, ax_t):
            ax.axhline(split_y, color='#555555', linestyle='--', linewidth=0.85, zorder=4)
            ax.axhspan(split_y, len(order) - 0.5, color='#eef1f4', alpha=0.65, zorder=0)

    # Panel (a): Physical cores bar + Active cores markers (dark silicon drop lines)
    for pos, r in enumerate(order):
        row = by_ratio[r]
        alpha_v = 1.0 if pos < n_pass else 0.58
        phys = int(row['physical'])
        act_h = int(row['active_bf16'])
        act_q = int(row['active_fp8'])
        act_e = int(row['active_fp4'])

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
    ax_c.set_yticklabels(order)
    ax_c.invert_yaxis()
    ax_c.set_xlim(0, int(meta['baseline_cores']) + 2.5)
    ax_c.set_xlabel('Core count')
    ax_c.set_title('(a)', pad=6)
    ax_c.grid(True, axis='x', linestyle=':', alpha=0.45, linewidth=0.5)
    ax_c.legend(loc='lower right', frameon=True, framealpha=0.92, fontsize=8.2, handletextpad=0.3)

    # Panel (b): Effective throughput vs 1:2:4 (solid = power-capped, light = area-only ideal)
    bar_h = 0.255
    for pos, r in enumerate(order):
        row = by_ratio[r]
        alpha_v = 1.0 if pos < n_pass else 0.58
        ideal_h = float(row['ideal_bf16_tf']) / b_h
        ideal_q = float(row['ideal_fp8_tf']) / b_q
        ideal_e = float(row['ideal_fp4_tf']) / b_e
        cap_h = float(row['eff_bf16_tf']) / b_h
        cap_q = float(row['eff_fp8_tf']) / b_q
        cap_e = float(row['eff_fp4_tf']) / b_e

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


def _draw_alluvial_panel_dac(ax, mix_rows_ctx, recipe_ids, panel_tag):
    """DAC 2027 风格单子图：三精度堆叠流向图。"""
    by_q = {r['recipe']: r for r in mix_rows_ctx}
    x = np.arange(len(recipe_ids))
    bar_w = 0.56

    h_vals = np.array([float(by_q[q]['bf16_pct']) for q in recipe_ids])
    q_vals = np.array([float(by_q[q]['fp8_pct']) for q in recipe_ids])
    e_vals = np.array([float(by_q[q]['fp4_pct']) for q in recipe_ids])

    for i in range(len(recipe_ids) - 1):
        x0, x1 = x[i] + bar_w / 2, x[i + 1] - bar_w / 2
        ax.fill([x0, x1, x1, x0], [0, 0, h_vals[i + 1], h_vals[i]], color=C_BF16, alpha=0.14, lw=0)
        ax.fill([x0, x1, x1, x0],
                [h_vals[i], h_vals[i + 1], h_vals[i + 1] + q_vals[i + 1], h_vals[i] + q_vals[i]],
                color=C_FP8, alpha=0.16, lw=0)
        ax.fill([x0, x1, x1, x0],
                [h_vals[i] + q_vals[i], h_vals[i + 1] + q_vals[i + 1], 100.0, 100.0],
                color=C_FP4, alpha=0.16, lw=0)

    ax.bar(x, h_vals, width=bar_w, color=C_BF16, edgecolor='white', lw=0.5, label=r'BF16 ($H$)')
    ax.bar(x, q_vals, bottom=h_vals, width=bar_w, color=C_FP8, edgecolor='white', lw=0.5, label=r'MXFP8 ($Q$)')
    ax.bar(x, e_vals, bottom=h_vals + q_vals, width=bar_w, color=C_FP4, edgecolor='white', lw=0.5, label=r'MXFP4 ($E$)')

    for i in range(len(recipe_ids)):
        for val, bot in ((h_vals[i], 0.0), (q_vals[i], h_vals[i]), (e_vals[i], h_vals[i] + q_vals[i])):
            if val >= 8.5:
                txt = '100%' if val >= 99.5 else f'{val:.1f}%'
                ax.text(x[i], bot + val / 2, txt, ha='center', va='center', fontsize=6.4, color='white')

    ax.set_xticks(x)
    ax.set_xticklabels(recipe_ids, fontsize=8.0)
    ax.set_ylim(0, 104)
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.grid(True, axis='y', linestyle=':', alpha=0.45, linewidth=0.5)
    ax.set_title(panel_tag, fontsize=8.5, pad=4)


def plot_precision_mix_combined_dac(meta, all_mix, stem_path: Path):
    """DAC 2027 规范 N×M 双模型三上下文精度负载占比对比图。"""
    import matplotlib.pyplot as plt

    models_meta = meta['models']
    contexts = meta['contexts']
    recipe_ids = meta['recipes']
    n_rows, n_cols = len(models_meta), len(contexts)

    fig, axes = plt.subplots(
        n_rows, n_cols, figsize=(TEXT_WIDTH * 1.48, 2.35 * n_rows),
        sharey=True, squeeze=False,
    )
    panel_letters = [chr(ord('a') + i) for i in range(n_rows * n_cols)]

    for r_idx, m_info in enumerate(models_meta):
        m_name = m_info['name']
        short_name = m_info['label'].split(' (')[0]
        for c_idx, ctx in enumerate(contexts):
            ax = axes[r_idx, c_idx]
            rows_ctx = [r for r in all_mix if r['model'] == m_name and r['context'] == ctx]
            attn_pct = float(rows_ctx[0]['attn_core_pct'])
            letter = panel_letters[r_idx * n_cols + c_idx]
            title_str = f'({letter}) {short_name} {ctx} (Attn {attn_pct:.1f}\\%)'
            _draw_alluvial_panel_dac(ax, rows_ctx, recipe_ids, title_str)
            if r_idx == n_rows - 1:
                ax.set_xlabel('Quantization recipe', fontsize=8.5)
        axes[r_idx, 0].set_ylabel('GEMM FLOPs share (\\%)', fontsize=8.5)

    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc='upper center', ncol=3, frameon=False,
               fontsize=8.5, bbox_to_anchor=(0.5, 1.02))
    fig.subplots_adjust(top=0.90, bottom=0.11, left=0.06, right=0.99, wspace=0.10, hspace=0.34)
    _save_fig(fig, stem_path)
    plt.close(fig)


def plot_speedup_by_context_dac(model_name, ratios, contexts, recipe_ids, score_rows, stem_path: Path):
    """DAC 2027 规范单模型 1×3 三上下文算子级加速比曲线图（实线=含 eta_K，虚线=理想值）。"""
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, len(contexts), figsize=(TEXT_WIDTH * 1.48, 3.05), sharey=True)
    if len(contexts) == 1:
        axes = [axes]
    lookup = {(r['context'], r['recipe'], r['ratio']): r for r in score_rows if r['model'] == model_name}
    x = np.arange(len(recipe_ids))

    for idx, (ax, ctx) in enumerate(zip(axes, contexts)):
        letter = chr(ord('a') + idx)
        for ratio in ratios:
            st = RATIO_STYLE.get(ratio, {'color': '#333333', 'marker': 'o', 'ls': '-', 'lw': 1.4})
            y_pad = [float(lookup[(ctx, q, ratio)]['speedup_padded']) for q in recipe_ids]
            y_idl = [float(lookup[(ctx, q, ratio)]['speedup_ideal']) for q in recipe_ids]

            if any(abs(a - b) > 0.012 for a, b in zip(y_pad, y_idl)):
                ax.plot(x, y_idl, color=st['color'], linestyle=':', linewidth=0.95, alpha=0.55)
            ax.plot(x, y_pad, label=ratio, color=st['color'], marker=st['marker'],
                    linestyle=st['ls'], linewidth=st['lw'], markersize=4.6)

        ax.axhline(1.0, color='#666666', linestyle=':', linewidth=0.8)
        ax.set_title(f'({letter}) Prefill {ctx}', fontsize=9.2, pad=5)
        ax.set_xticks(x)
        ax.set_xticklabels(recipe_ids, fontsize=8.2)
        ax.set_xlabel('Quantization recipe', fontsize=8.8)
        ax.set_ylim(0.74, 2.25)
        ax.grid(True, linestyle=':', alpha=0.45, linewidth=0.5)

        q_last = recipe_ids[-1]
        end_vals = sorted([(float(lookup[(ctx, q_last, r)]['speedup_padded']), r) for r in ratios])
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result-dir', type=Path, default=ROOT / 'results/operator_dse_v2')
    parser.add_argument('--out-dir', type=Path, default=None, help='默认输出到 --result-dir 目录下')
    args = parser.parse_args()

    res_dir = args.result_dir.resolve()
    out_dir = (args.out_dir or res_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    configure_dac_style(out_dir / '.mplcache')

    meta = json.loads((res_dir / 'run_meta.json').read_text())
    hw_eff_rows = _read_csv(res_dir / 'hardware_effective.csv')
    all_mix = _read_csv(res_dir / 'precision_mix.csv')
    all_scores = _read_csv(res_dir / 'operator_scores.csv')

    plot_hardware_screening_dac(meta, hw_eff_rows, out_dir / 'hardware_11to6_screening')
    plot_precision_mix_combined_dac(meta, all_mix, out_dir / 'both_models_precision_mix_2x3')
    for m_info in meta['models']:
        plot_speedup_by_context_dac(
            m_info['name'], meta['passed_ratios'], meta['contexts'], meta['recipes'],
            all_scores, out_dir / f"{m_info['slug']}_speedup_by_context",
        )

    print(f'Done (plotting only)! Figures written to: {out_dir}')


if __name__ == '__main__':
    main()
