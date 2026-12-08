"""DAC 2027 publication-grade multi-model DSE figures (PDF + PNG).

Follows .skill/dac2027_picture_skill/SKILL.md:
- Reuses figure_style.py (IEEEtran serif typography, clean spines, no chart-junk titles).
- Exports both vector PDF and high-DPI PNG previews.
- Four figures:
  1. fig1_hardware_budget: (a) dark-silicon core throttling; (b) area-only ideal vs power-capped TFLOPS.
  2. fig2_pareto_strategy: worst-case floor vs peak speedup Pareto frontiers (P0-P4 & P0-P5).
  3. fig3_alpha_beta_minimax: 2x5 (alpha, beta) Minimax-Regret phase maps with sub-cell voting.
  4. fig4_scenario_heatmap: P0-P5 heatmaps with unified GM and Max-Regret evaluation columns.
"""
import csv
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from area_model.chip import Chip, number, service_times
from figure_style import TEXT_WIDTH, configure

RESULTS_ROOT = ROOT / 'results'
OUT_DIR = RESULTS_ROOT / 'multi_model_figures'

configure(Path('/tmp/mpl-dp-puzzle'))
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

# Restrained DAC 2027 / IEEEtran colorblind-friendly palette
PALETTE = {
    '1:2:4':  '#9AA1A9',
    '1:2:6':  '#7AA6C2',
    '1:2:8':  '#3572A5',
    '1:2:12': '#1D4E78',
    '1:2:16': '#0E2F4C',
    '1:4:4':  '#D97B29',
    '1:6:4':  '#B5521C',
    '1:8:4':  '#7F320D',
    '1:4:8':  '#CF8A22',
    '1:6:12': '#7F5AA2',
    '1:8:16': '#26796A',
}

MODELS_5 = [
    ('(a) Qwen3-32B',       'canonical_qwen3_32b'),
    ('(b) Qwen3-235B',      'canonical_qwen3_235b'),
    ('(c) gpt-oss-120b',    'canonical_gpt_oss_120b'),
    ('(d) Qwen4-35B',       'canonical_qwen4_35b'),
    ('(e) DeepSeek-V4.1',   'canonical_deepseek_v41'),
]


def load_weighted_work(folder):
    work = {}
    with (RESULTS_ROOT / folder / 'weighted_work.csv').open(newline='') as f:
        for r in csv.DictReader(f):
            if r['length_method'] == 'upper_edge':
                work[r['scenario']] = np.array([
                    float(r['H_mean_flops']),
                    float(r['Q_mean_flops']),
                    float(r['E_mean_flops']),
                ])
    return work


def load_fixed_speedups(folder):
    sp = {}
    ratios = []
    with (RESULTS_ROOT / folder / 'fixed_scores.csv').open(newline='') as f:
        for r in csv.DictReader(f):
            rt = r['ratio']
            if rt not in ratios:
                ratios.append(rt)
            sp[(rt, r['scenario'])] = float(r['speedup'])
    return ratios, sp


def _save(fig, stem):
    for ext in ('pdf', 'png'):
        p = OUT_DIR / f'{stem}.{ext}'
        fig.savefig(p, dpi=240, bbox_inches='tight', pad_inches=0.04)
    print(f'Saved {OUT_DIR / stem}.{{pdf,png}}')


def plot_fig1_hardware():
    """(a) Physical vs power-capped active cores; (b) Ideal (area-only) vs Capped (area+power) throughput."""
    hw_path = RESULTS_ROOT / 'canonical_deepseek_v41/hardware.csv'
    by_ratio, ratios = {}, []
    with hw_path.open(newline='') as f:
        for r in csv.DictReader(f):
            rt = r['ratio']
            if rt not in by_ratio:
                ratios.append(rt)
                by_ratio[rt] = {}
            by_ratio[rt][r['mode']] = r

    y = np.arange(len(ratios))
    phys = np.array([int(by_ratio[rt]['BF16']['physical']) for rt in ratios], dtype=float)
    act_h = np.array([int(by_ratio[rt]['BF16']['active']) for rt in ratios], dtype=float)
    act_q = np.array([int(by_ratio[rt]['MXFP8']['active']) for rt in ratios], dtype=float)
    act_e = np.array([int(by_ratio[rt]['MXFP4']['active']) for rt in ratios], dtype=float)

    tf_h = np.array([float(by_ratio[rt]['BF16']['tflops']) for rt in ratios])
    tf_q = np.array([float(by_ratio[rt]['MXFP8']['tflops']) for rt in ratios])
    tf_e = np.array([float(by_ratio[rt]['MXFP4']['tflops']) for rt in ratios])

    # Unconstrained-power (area-only, all physical cores active) throughput
    ideal_h = tf_h * (phys / np.maximum(act_h, 1))
    ideal_q = tf_q * (phys / np.maximum(act_q, 1))
    ideal_e = tf_e * (phys / np.maximum(act_e, 1))

    g_h, g_q, g_e = tf_h / tf_h[0], tf_q / tf_q[0], tf_e / tf_e[0]
    ig_h, ig_q, ig_e = ideal_h / tf_h[0], ideal_q / tf_q[0], ideal_e / tf_e[0]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(TEXT_WIDTH * 1.38, 4.35), sharey=True,
                                   gridspec_kw={'width_ratios': [0.95, 1.45]})

    # (a) Core throttling
    ax1.barh(y, phys, height=0.60, color='#E4E9EF', edgecolor='#8B97A4', linewidth=0.6, label='Physical')
    ax1.scatter(act_h, y - 0.16, color='#2B547E', marker='o', s=28, zorder=4, label='BF16')
    ax1.scatter(act_q, y,        color='#CF7F22', marker='s', s=26, zorder=4, label='MXFP8')
    ax1.scatter(act_e, y + 0.16, color='#7F5AA2', marker='^', s=30, zorder=4, label='MXFP4')
    for i in range(len(ratios)):
        if act_q[i] < phys[i]:
            ax1.plot([act_q[i], phys[i]], [y[i], y[i]], color='#CF7F22', lw=0.9, ls=':', alpha=0.85)
        if act_e[i] < phys[i]:
            ax1.plot([act_e[i], phys[i]], [y[i] + 0.16, y[i] + 0.16], color='#7F5AA2', lw=0.9, ls=':', alpha=0.85)
    ax1.set_yticks(y)
    ax1.set_yticklabels(ratios, fontsize=8.5)
    ax1.invert_yaxis()
    ax1.set_xlim(0, 39)
    ax1.set_xlabel('Core count', fontsize=9)
    ax1.set_title('(a)', fontsize=10, pad=5)
    ax1.grid(axis='x', ls=':', alpha=0.35)
    ax1.legend(loc='lower right', fontsize=7.5, frameon=True, facecolor='white', framealpha=0.92, edgecolor='#CCCCCC')

    # (b) Ideal (area-only, hatched/translucent) vs Power-capped (solid)
    h = 0.24
    ax2.axvline(1.0, color='#555555', ls='--', lw=0.75, alpha=0.7)
    # Ideal bars behind
    ax2.barh(y - h, ig_h, height=h, color='#2B547E', alpha=0.18, edgecolor='#2B547E', lw=0.55, ls='--')
    ax2.barh(y,     ig_q, height=h, color='#CF7F22', alpha=0.18, edgecolor='#CF7F22', lw=0.55, ls='--')
    ax2.barh(y + h, ig_e, height=h, color='#7F5AA2', alpha=0.18, edgecolor='#7F5AA2', lw=0.55, ls='--',
             label='Ideal (area-only, no power cap)')
    # Capped solid bars in front
    ax2.barh(y - h, g_h, height=h, color='#2B547E', alpha=0.92, label='BF16 capped (base 295 TF)')
    ax2.barh(y,     g_q, height=h, color='#CF7F22', alpha=0.92, label='MXFP8 capped (base 590 TF)')
    ax2.barh(y + h, g_e, height=h, color='#7F5AA2', alpha=0.92, label='MXFP4 capped (base 1180 TF)')

    for i in range(len(ratios)):
        # Label capped TFLOPS; if throttled, show capped -> ideal
        ax2.text(max(g_q[i], ig_q[i]) + 0.03, y[i],
                 f'{g_q[i]:.2f}$\\times$' + (f' ({ig_q[i]:.2f}$\\times$)' if ig_q[i] - g_q[i] > 0.05 else ''),
                 va='center', fontsize=6.6, color='#9E5B11')
        ax2.text(max(g_e[i], ig_e[i]) + 0.03, y[i] + h,
                 f'{g_e[i]:.2f}$\\times$' + (f' ({ig_e[i]:.2f}$\\times$)' if ig_e[i] - g_e[i] > 0.05 else ''),
                 va='center', fontsize=6.6, color='#5E3D80')

    ax2.set_xlim(0, 3.65)
    ax2.set_xlabel('Effective throughput vs 1:2:4 ($\\times$)  [solid = capped, dashed = area-only ideal]', fontsize=8.8)
    ax2.set_title('(b)', fontsize=10, pad=5)
    ax2.grid(axis='x', ls=':', alpha=0.35)
    ax2.legend(loc='upper right', fontsize=7.2, frameon=True, facecolor='white', framealpha=0.92, edgecolor='#CCCCCC')

    fig.tight_layout(w_pad=1.0)
    _save(fig, 'fig1_hardware_budget')
    plt.close(fig)


def plot_fig2_pareto():
    """Clean DAC 2027 2x3 Pareto frontiers with shaded floor zones and zero label overlap."""
    chosen = [
        ('Qwen3-32B',     'canonical_qwen3_32b'),
        ('Qwen4-35B-A3B', 'canonical_qwen4_35b'),
        ('DeepSeek-V4.1', 'canonical_deepseek_v41'),
    ]
    scopes = [
        ('P0--P4', ['P0', 'P1', 'P2', 'P3', 'P4']),
        ('P0--P5', ['P0', 'P1', 'P2', 'P3', 'P4', 'P5']),
    ]
    panel_tags = [['(a)', '(b)', '(c)'], ['(d)', '(e)', '(f)']]

    # Hand-tuned (dx, dy) offsets in points for clean, overlap-free typography
    OFFSETS = {
        '1:2:4':  (-12, 7),
        '1:2:6':  (6, -2),
        '1:2:8':  (6, 5),
        '1:2:12': (6, 4),
        '1:2:16': (6, -3),
        '1:4:4':  (6, -10),
        '1:6:4':  (-4, 7),
        '1:4:8':  (7, -8),
        '1:6:12': (-30, -11),
        '1:8:16': (6, 6),
    }

    fig, axes = plt.subplots(2, 3, figsize=(TEXT_WIDTH * 1.48, 5.55), sharex=True)

    for ri, (sname, stages) in enumerate(scopes):
        for ci, (mname, folder) in enumerate(chosen):
            ax = axes[ri, ci]
            ratios, sp = load_fixed_speedups(folder)
            best_s = {s: max(sp[(rt, s)] for rt in ratios) for s in stages}
            mins = {rt: min(sp[(rt, s)] for s in stages) for rt in ratios}
            peaks = {rt: max(sp[(rt, s)] for s in stages) for rt in ratios}
            regrets = {rt: max(1.0 - sp[(rt, s)] / best_s[s] for s in stages) for rt in ratios}
            mm_rt = min(ratios, key=lambda rt: regrets[rt])

            # Soft shaded decision zones
            ax.axvspan(0.90, 1.04, color='#EAF4EE', alpha=0.65, zorder=0)
            ax.axvspan(0.80, 0.90, color='#FDF4E7', alpha=0.55, zorder=0)
            ax.axvline(0.90, color='#26796A', ls='--', lw=0.85, alpha=0.85, zorder=1)
            ax.axvline(0.80, color='#CF7F22', ls=':', lw=0.95, alpha=0.9, zorder=1)
            ax.axhline(1.00, color='#888888', ls='-', lw=0.55, alpha=0.5, zorder=1)

            pareto = []
            for rt in ratios:
                dom = any(
                    (mins[o] >= mins[rt] and peaks[o] >= peaks[rt])
                    and (mins[o] > mins[rt] or peaks[o] > peaks[rt])
                    for o in ratios if o != rt
                )
                if not dom:
                    pareto.append(rt)
            pareto.sort(key=lambda rt: mins[rt])
            ax.plot([mins[rt] for rt in pareto], [peaks[rt] for rt in pareto],
                    color='#2C3E50', lw=1.25, zorder=3)

            for rt in ratios:
                x, y = mins[rt], peaks[rt]
                is_mm, is_p = (rt == mm_rt), (rt in pareto)
                ax.scatter(
                    x, y,
                    s=115 if is_mm else (52 if is_p else 28),
                    marker='*' if is_mm else 'o',
                    color=PALETTE[rt],
                    edgecolors='#111111' if (is_mm or is_p) else 'none',
                    linewidths=0.75 if is_mm else 0.55,
                    alpha=1.0 if (is_mm or is_p) else 0.35,
                    zorder=6 if is_mm else (5 if is_p else 2),
                )
                if is_mm or is_p or rt == '1:4:8':
                    dx, dy = OFFSETS.get(rt, (5, 4))
                    # Local disambiguation for crowded upper-right clusters
                    if ri == 0 and ci == 2 and rt == '1:6:12':
                        dx, dy = (-36, -13)
                    elif ri == 0 and ci == 2 and rt == '1:4:8':
                        dx, dy = (6, -9)
                    elif ri == 0 and ci == 1 and rt == '1:4:4':
                        dx, dy = (-24, -12)
                    elif ri == 0 and ci == 1 and rt == '1:2:8':
                        dx, dy = (5, 6)
                    elif ri == 1 and ci == 2 and rt == '1:8:16':
                        dx, dy = (-34, 6)
                    lbl = rt + ('*' if is_mm else '')
                    ax.annotate(
                        lbl, (x, y), xytext=(dx, dy), textcoords='offset points',
                        fontsize=7.3, fontweight='bold' if (is_mm or is_p) else 'normal',
                        color='#111111',
                        arrowprops=dict(arrowstyle='-', lw=0.45, color='#666666') if abs(dx) > 16 or abs(dy) > 10 else None,
                    )

            ax.set_xlim(0.55, 1.035)
            ax.set_ylim(0.94, 1.98 if ri == 1 else 1.64)
            ax.set_xticks([0.60, 0.70, 0.80, 0.90, 1.00])
            ax.grid(True, ls=':', alpha=0.3)
            ax.set_title(f'{panel_tags[ri][ci]} {mname} ({sname})', fontsize=9.2, pad=4)
            if ci == 0:
                ax.set_ylabel('Peak scenario speedup ($\\times$)', fontsize=8.8)
            if ri == 1:
                ax.set_xlabel('Worst-case floor speedup ($\\times$)', fontsize=8.8)
            if ri == 0 and ci == 0:
                ax.text(0.906, 1.57, '$\\ge 90\\%$', fontsize=7.2, color='#26796A')
                ax.text(0.806, 1.57, '$\\ge 80\\%$', fontsize=7.2, color='#B56614')

    fig.tight_layout(h_pad=0.9, w_pad=0.8)
    _save(fig, 'fig2_pareto_strategy')
    plt.close(fig)


def plot_fig3_alpha_beta_minimax():
    """2x5 (alpha, beta) Minimax-Regret phase maps using 5x5 sub-cell majority voting to suppress grid jitter."""
    chip = Chip(ROOT / 'area_model/hardware/dp11_k_ext.csv', {'baseline': '1:2:4', 'baseline_cores': 36, 'dp_per_core': 256})
    n_a, n_b, sub = 25, 10, 5
    a_edges = np.linspace(0.25, 0.50, n_a + 1)
    b_edges = np.linspace(1.00, 2.00, n_b + 1)

    # Precompute sub-cell rates once
    sub_rates = {}
    for ai in range(n_a):
        a_pts = np.linspace(a_edges[ai] + 0.001, a_edges[ai + 1] - 0.001, sub)
        phys_list = [chip.counts(number(f'{a:.5f}')) for a in a_pts]
        for bi in range(n_b):
            b_pts = np.linspace(b_edges[bi] + 0.01, b_edges[bi + 1] - 0.01, sub)
            cell_rates = []
            for phys in phys_list:
                for b in b_pts:
                    cell_rates.append(chip.active(phys, number(f'{b:.5f}')) * chip.rate)
            sub_rates[(ai, bi)] = cell_rates

    scopes = [
        ('P0--P4', ['P0', 'P1', 'P2', 'P3', 'P4']),
        ('P0--P5', ['P0', 'P1', 'P2', 'P3', 'P4', 'P5']),
    ]

    fig, axes = plt.subplots(2, 5, figsize=(TEXT_WIDTH * 1.52, 4.45), sharex=True, sharey=True)
    used = set()

    for ri, (sname, stages) in enumerate(scopes):
        for ci, (mname, folder) in enumerate(MODELS_5):
            ax = axes[ri, ci]
            work = load_weighted_work(folder)
            demand = np.array([work[s] for s in stages])
            for bi in range(n_b):
                for ai in range(n_a):
                    votes = np.zeros(len(chip.ratios), dtype=int)
                    for rates in sub_rates[(ai, bi)]:
                        times = np.array([service_times(w, rates) for w in demand])
                        speedups = times[:, [chip.base]] / times
                        regrets = (1.0 - speedups / speedups.max(axis=1, keepdims=True)).max(axis=0)
                        votes[int(np.argmin(regrets))] += 1
                    w_rt = chip.ratios[int(np.argmax(votes))]
                    used.add(w_rt)
                    ax.add_patch(mpatches.Rectangle(
                        (a_edges[ai], b_edges[bi]), 0.01, 0.1,
                        facecolor=PALETTE[w_rt], edgecolor='white', lw=0.22,
                    ))
            ax.axvline(0.327, color='#111111', ls='--', lw=0.85, alpha=0.85)
            ax.set_xlim(0.25, 0.50)
            ax.set_ylim(1.0, 2.0)
            ax.set_xticks([0.25, 0.35, 0.50])
            ax.set_yticks([1.0, 1.2, 1.4, 1.6, 1.8, 2.0])
            if ri == 0:
                ax.set_title(mname, fontsize=8.8, pad=4)
            if ci == 0:
                ax.set_ylabel(f'{sname}  $\\beta$', fontsize=9)
            if ri == 1:
                ax.set_xlabel('$\\alpha$', fontsize=9)

    ordered = [r for r in chip.ratios if r in used]
    handles = [mpatches.Patch(color=PALETTE[r], label=r) for r in ordered]
    fig.legend(handles=handles, loc='lower center', ncol=len(handles), frameon=False,
               fontsize=8.5, bbox_to_anchor=(0.5, -0.02))
    fig.tight_layout(rect=[0, 0.05, 1, 1], w_pad=0.5, h_pad=0.6)
    _save(fig, 'fig3_alpha_beta_minimax')
    plt.close(fig)


def plot_fig4_heatmaps():
    """1x3 heatmaps (P0-P5) + unified GM and Max-Regret evaluation columns (no equal-weight All)."""
    chosen = [
        ('(a) Qwen3-32B',     'canonical_qwen3_32b'),
        ('(b) Qwen4-35B-A3B', 'canonical_qwen4_35b'),
        ('(c) DeepSeek-V4.1', 'canonical_deepseek_v41'),
    ]
    stages = ['P0', 'P1', 'P2', 'P3', 'P4', 'P5']
    col_labels = [*stages, 'GM', 'R4\\%', 'R5\\%']

    fig, axes = plt.subplots(1, 3, figsize=(TEXT_WIDTH * 1.62, 4.35), sharey=True)
    cmap_sp = plt.cm.RdBu
    norm_sp = matplotlib.colors.TwoSlopeNorm(vmin=0.60, vcenter=1.00, vmax=1.90)
    cmap_reg = plt.cm.YlOrRd
    norm_reg = matplotlib.colors.Normalize(vmin=8.0, vmax=55.0)

    for idx, (mname, folder) in enumerate(chosen):
        ax = axes[idx]
        ratios, sp = load_fixed_speedups(folder)
        mat_s = np.array([[sp[(rt, s)] for s in stages] for rt in ratios])
        gm = np.exp(np.mean(np.log(mat_s), axis=1))
        reg4 = (1.0 - mat_s[:, :5] / mat_s[:, :5].max(axis=0, keepdims=True)).max(axis=1) * 100.0
        reg5 = (1.0 - mat_s / mat_s.max(axis=0, keepdims=True)).max(axis=1) * 100.0

        # Draw speedup columns (0..6: P0..P5 + GM)
        sp_block = np.column_stack([mat_s, gm])
        im = ax.imshow(sp_block, cmap=cmap_sp, norm=norm_sp, aspect='auto',
                       extent=[-0.5, 6.5, len(ratios) - 0.5, -0.5])
        # Draw regret columns (7..8: R4%, R5%)
        reg_block = np.column_stack([reg4, reg5])
        ax.imshow(reg_block, cmap=cmap_reg, norm=norm_reg, aspect='auto',
                  extent=[6.5, 8.5, len(ratios) - 0.5, -0.5])

        # White visual separator before unified evaluation columns
        ax.axvline(5.5, color='white', lw=2.2)
        ax.axvline(6.5, color='white', lw=1.2)

        best_sp_col = sp_block.max(axis=0)
        best_reg_col = reg_block.min(axis=0)

        for i in range(len(ratios)):
            for j in range(7):
                val = sp_block[i, j]
                is_b = np.isclose(val, best_sp_col[j], atol=1e-4)
                c = 'white' if (val < 0.74 or val > 1.52) else '#111111'
                ax.text(j, i, f'{val:.2f}', ha='center', va='center', fontsize=7.0,
                        fontweight='bold' if is_b else 'normal', color=c)
                if is_b:
                    ax.add_patch(mpatches.Rectangle((j - 0.47, i - 0.47), 0.94, 0.94,
                                                    fill=False, edgecolor='#111111', lw=1.1))
            for k in range(2):
                j = 7 + k
                val = reg_block[i, k]
                is_b = np.isclose(val, best_reg_col[k], atol=1e-3)
                c = 'white' if val > 38.0 else '#111111'
                ax.text(j, i, f'{val:.0f}', ha='center', va='center', fontsize=7.0,
                        fontweight='bold' if is_b else 'normal', color=c)
                if is_b:
                    ax.add_patch(mpatches.Rectangle((j - 0.47, i - 0.47), 0.94, 0.94,
                                                    fill=False, edgecolor='#111111', lw=1.1))

        ax.set_xlim(-0.5, 8.5)
        ax.set_xticks(np.arange(len(col_labels)))
        ax.set_xticklabels(col_labels, fontsize=7.6)
        ax.set_yticks(np.arange(len(ratios)))
        ax.set_yticklabels(ratios, fontsize=8.2)
        ax.set_title(mname, fontsize=9.5, pad=6)

    cbar = fig.colorbar(im, ax=axes, orientation='horizontal', fraction=0.045, pad=0.12, aspect=48)
    cbar.set_label('Speedup vs 1:2:4 ($\\times$)   [GM = geomean; R4\\%/R5\\% = Max Regret (\\%) on P0--P4 / P0--P5, lower is better]', fontsize=8.2)
    fig.subplots_adjust(left=0.06, right=0.99, top=0.91, bottom=0.22, wspace=0.07)
    _save(fig, 'fig4_scenario_heatmap')
    plt.close(fig)


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    plot_fig1_hardware()
    plot_fig2_pareto()
    plot_fig3_alpha_beta_minimax()
    plot_fig4_heatmaps()


if __name__ == '__main__':
    main()
