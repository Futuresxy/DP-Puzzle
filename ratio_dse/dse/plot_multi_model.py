"""DAC 2027 publication-grade multi-model DSE figures (PDF + PNG).

Generates 4 clean, presentation-ready figures under `<results_dir>/multi_model_figures/`:
  1. fig1_hardware_budget:     11-ratio hardware overview grouped into Stage-2 retained (6, ΔT >= 15%) vs pruned (5, ΔT < 15%).
  2. fig2_migration_curves:    1x3 speedup trajectory curves across P0--P5 for Qwen3-32B, Qwen4-35B-A3B, DeepSeek-V4.1.
  3. fig3_pareto_strategy:     2x3 Balanced (Min Worst-Case Gap ★) vs Specialist (Pareto Frontier) strategy map.
  4. fig4_alpha_gamma_minimax: 2x3 (alpha, gamma) robustness phase map with dominant-ratio win-share badges.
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

from area_model.chip import Chip, number, service_times
from figure_style import TEXT_WIDTH, configure

RESULTS_ROOT = ROOT / 'results'

configure(Path('/tmp/mpl-dp-puzzle'))
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import matplotlib.lines as mlines

PALETTE = {
    '1:2:4':  '#7B848E',
    '1:2:6':  '#7AA6C2',
    '1:2:8':  '#2D6A9F',
    '1:2:12': '#143D66',
    '1:2:16': '#0A2540',
    '1:4:4':  '#D97B29',
    '1:6:4':  '#B5521C',
    '1:8:4':  '#7F320D',
    '1:4:8':  '#C98A12',
    '1:6:12': '#7F5AA2',
    '1:8:16': '#26796A',
}

MODELS_3 = [
    ('(a) Qwen3-32B (Full Attn)',      'qwen3_32b'),
    ('(b) Qwen4-35B-A3B (Linear MoE)', 'qwen4_35b_a3b'),
    ('(c) DeepSeek-V4.1 (Sparse MoE)', 'deepseek_v41'),
]


def load_weighted_work(base_dir: Path, folder: str):
    work = {}
    with (base_dir / folder / 'weighted_work.csv').open(newline='') as f:
        for r in csv.DictReader(f):
            if r['length_method'] == 'upper_edge':
                work[r['scenario']] = np.array([
                    float(r['H_mean_flops']),
                    float(r['Q_mean_flops']),
                    float(r['E_mean_flops']),
                ])
    return work


def load_fixed_speedups(base_dir: Path, folder: str):
    sp = {}
    ratios = []
    with (base_dir / folder / 'fixed_scores.csv').open(newline='') as f:
        for r in csv.DictReader(f):
            rt = r['ratio']
            if rt not in ratios:
                ratios.append(rt)
            sp[(rt, r['scenario'])] = float(r['speedup'])
    return ratios, sp


def _save(fig, out_dir: Path, stem: str):
    for ext in ('pdf', 'png'):
        p = out_dir / f'{stem}.{ext}'
        fig.savefig(p, dpi=240, bbox_inches='tight', pad_inches=0.04)
    print(f'Saved {out_dir / stem}.{{pdf,png}}')


def plot_fig1_hardware(base_dir: Path, out_dir: Path):
    """11-ratio hardware overview grouped into Stage-2 retained (6, marginal gain >=15%) vs pruned (5, <15%)."""
    manifest = json.loads((base_dir / MODELS_3[0][1] / 'manifest.json').read_text())
    cfg = manifest['config']
    chip11 = Chip(ROOT / 'area_model/hardware/dp11_k_ext.csv', cfg)
    hw11, _, _ = chip11.hardware(
        number(cfg['alpha']),
        number(cfg.get('power_scale', cfg.get('beta', '1.0'))),
        number(cfg.get('area_scale', '1.0')),
        number(cfg.get('gamma', '0.65')),
    )
    by_ratio = {}
    for r in hw11:
        by_ratio.setdefault(r['ratio'], {})[r['mode']] = r

    retained = ['1:2:4', '1:2:6', '1:2:8', '1:2:12', '1:4:4', '1:4:8']
    pruned = ['1:2:16', '1:6:4', '1:8:4', '1:6:12', '1:8:16']
    ratios = retained + pruned
    n_ret = len(retained)

    y = np.arange(len(ratios), dtype=float)
    y[n_ret:] += 0.45

    phys = np.array([int(by_ratio[rt]['BF16']['physical']) for rt in ratios], dtype=float)
    act_h = np.array([int(by_ratio[rt]['BF16']['active']) for rt in ratios], dtype=float)
    act_q = np.array([int(by_ratio[rt]['MXFP8']['active']) for rt in ratios], dtype=float)
    act_e = np.array([int(by_ratio[rt]['MXFP4']['active']) for rt in ratios], dtype=float)

    tf_h = np.array([float(by_ratio[rt]['BF16']['tflops']) for rt in ratios])
    tf_q = np.array([float(by_ratio[rt]['MXFP8']['tflops']) for rt in ratios])
    tf_e = np.array([float(by_ratio[rt]['MXFP4']['tflops']) for rt in ratios])

    ideal_h = tf_h * (phys / np.maximum(act_h, 1))
    ideal_q = tf_q * (phys / np.maximum(act_q, 1))
    ideal_e = tf_e * (phys / np.maximum(act_e, 1))

    g_h, g_q, g_e = tf_h / tf_h[0], tf_q / tf_q[0], tf_e / tf_e[0]
    ig_h, ig_q, ig_e = ideal_h / tf_h[0], ideal_q / tf_q[0], ideal_e / tf_e[0]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(TEXT_WIDTH * 1.42, 4.75), sharey=True,
                                   gridspec_kw={'width_ratios': [0.98, 1.48]})

    sep_y = n_ret - 0.5 + 0.225
    y_bot = y[-1] + 0.62
    y_top = y[0] - 0.62

    for ax in (ax1, ax2):
        ax.axhspan(sep_y, y_bot, color='#F2F3F5', alpha=0.85, zorder=0)
        ax.axhline(sep_y, color='#555555', ls='--', lw=0.95, alpha=0.85, zorder=5)

    for i in range(len(ratios)):
        is_ret = i < n_ret
        a_bar = 1.0 if is_ret else 0.55
        a_pt = 1.0 if is_ret else 0.58
        ax1.barh(y[i], phys[i], height=0.58,
                 color='#DCE5EF' if is_ret else '#E6E8EC',
                 edgecolor='#6E7F91' if is_ret else '#A5ACB5',
                 linewidth=0.65 if is_ret else 0.5, alpha=a_bar, zorder=2,
                 label='Physical' if i == 0 else None)
        ax1.scatter(act_h[i], y[i] - 0.16, color='#2B547E', marker='o', s=28, alpha=a_pt, zorder=4,
                    label='BF16' if i == 0 else None)
        ax1.scatter(act_q[i], y[i],        color='#CF7F22', marker='s', s=26, alpha=a_pt, zorder=4,
                    label='MXFP8' if i == 0 else None)
        ax1.scatter(act_e[i], y[i] + 0.16, color='#7F5AA2', marker='^', s=30, alpha=a_pt, zorder=4,
                    label='MXFP4' if i == 0 else None)
        if act_q[i] < phys[i]:
            ax1.plot([act_q[i], phys[i]], [y[i], y[i]], color='#CF7F22', lw=0.9, ls=':', alpha=0.85 * a_pt, zorder=3)
        if act_e[i] < phys[i]:
            ax1.plot([act_e[i], phys[i]], [y[i] + 0.16, y[i] + 0.16], color='#7F5AA2', lw=0.9, ls=':', alpha=0.85 * a_pt, zorder=3)

    ax1.set_yticks(y)
    ax1.set_yticklabels(ratios, fontsize=8.4)
    for idx, tick in enumerate(ax1.get_yticklabels()):
        if idx < n_ret:
            tick.set_fontweight('bold')
            tick.set_color('#111111')
        else:
            tick.set_color('#666666')
    ax1.set_ylim(y_bot, y_top)
    ax1.set_xlim(0, 39.5)
    ax1.set_xlabel('Core count', fontsize=9)
    ax1.set_title('(a)', fontsize=10, pad=5)
    ax1.grid(axis='x', ls=':', alpha=0.35)
    ax1.legend(loc='lower right', fontsize=7.3, frameon=True, facecolor='white', framealpha=0.94, edgecolor='#CCCCCC')

    h = 0.23
    ax2.axvline(1.0, color='#555555', ls='--', lw=0.75, alpha=0.65, zorder=1)
    for i in range(len(ratios)):
        is_ret = i < n_ret
        a_solid = 0.92 if is_ret else 0.45
        a_ideal = 0.18 if is_ret else 0.12
        ax2.barh(y[i] - h, ig_h[i], height=h, color='#2B547E', alpha=a_ideal, edgecolor='#2B547E', lw=0.5, ls='--', zorder=2)
        ax2.barh(y[i],     ig_q[i], height=h, color='#CF7F22', alpha=a_ideal, edgecolor='#CF7F22', lw=0.5, ls='--', zorder=2)
        ax2.barh(y[i] + h, ig_e[i], height=h, color='#7F5AA2', alpha=a_ideal, edgecolor='#7F5AA2', lw=0.5, ls='--', zorder=2,
                 label='Ideal (area-only, no power cap)' if i == 0 else None)
        ax2.barh(y[i] - h, g_h[i], height=h, color='#2B547E', alpha=a_solid, zorder=3,
                 label='BF16 capped (base 295 TF)' if i == 0 else None)
        ax2.barh(y[i],     g_q[i], height=h, color='#CF7F22', alpha=a_solid, zorder=3,
                 label='MXFP8 capped (base 590 TF)' if i == 0 else None)
        ax2.barh(y[i] + h, g_e[i], height=h, color='#7F5AA2', alpha=a_solid, zorder=3,
                 label='MXFP4 capped (base 1180 TF)' if i == 0 else None)

        c_q = '#9E5B11' if is_ret else '#8C735B'
        c_e = '#5E3D80' if is_ret else '#7A6D8A'
        ax2.text(max(g_q[i], ig_q[i]) + 0.03, y[i],
                 f'{g_q[i]:.2f}$\\times$' + (f' ({ig_q[i]:.2f}$\\times$)' if ig_q[i] - g_q[i] > 0.05 else ''),
                 va='center', fontsize=6.6, color=c_q, fontweight='bold' if is_ret else 'normal')
        ax2.text(max(g_e[i], ig_e[i]) + 0.03, y[i] + h,
                 f'{g_e[i]:.2f}$\\times$' + (f' ({ig_e[i]:.2f}$\\times$)' if ig_e[i] - g_e[i] > 0.05 else ''),
                 va='center', fontsize=6.6, color=c_e, fontweight='bold' if is_ret else 'normal')

    ax2.text(3.58, sep_y - 0.18, 'Stage-2 evaluated (step gain $\\ge 15\\%$)',
             ha='right', va='bottom', fontsize=7.5, fontweight='bold', color='#1F4E5F')
    ax2.text(3.58, sep_y + 0.20, 'Pruned (marginal gain $< 15\\%$)',
             ha='right', va='top', fontsize=7.5, style='italic', color='#555555')

    ax2.set_xlim(0, 3.65)
    ax2.set_xlabel('Effective throughput vs 1:2:4 ($\\times$)  [solid = capped, dashed = area-only ideal]', fontsize=8.8)
    ax2.set_title('(b)', fontsize=10, pad=5)
    ax2.grid(axis='x', ls=':', alpha=0.35)
    ax2.legend(loc='upper right', fontsize=7.1, frameon=True, facecolor='white', framealpha=0.94, edgecolor='#CCCCCC')

    fig.tight_layout(w_pad=1.0)
    _save(fig, out_dir, 'fig1_hardware_budget')
    plt.close(fig)


def plot_fig2_migration_curves(base_dir: Path, out_dir: Path):
    """1x3 intuitive speedup trajectory curves across P0--P5 (replaces dense heatmap)."""
    stages = ['P0', 'P1', 'P2', 'P3', 'P4', 'P5']
    x = np.arange(len(stages))
    STYLES = {
        '1:2:6':  dict(marker='o', ls='--', lw=1.45, ms=4.8),
        '1:2:8':  dict(marker='^', ls='-',  lw=1.75, ms=5.5),
        '1:2:12': dict(marker='v', ls='-',  lw=1.75, ms=5.5),
        '1:4:4':  dict(marker='s', ls='-.', lw=1.75, ms=5.0),
        '1:4:8':  dict(marker='*', ls='-',  lw=2.35, ms=8.0),
    }

    fig, axes = plt.subplots(1, 3, figsize=(TEXT_WIDTH * 1.56, 3.55), sharey=True)

    for idx, (mname, folder) in enumerate(MODELS_3):
        ax = axes[idx]
        ratios, sp = load_fixed_speedups(base_dir, folder)

        # Baseline 1:2:4 reference line
        ax.axhline(1.0, color='#666666', ls=':', lw=1.1, zorder=1, label='1:2:4 (baseline)' if idx == 0 else None)
        # Subtle shading separating Near-term (P0-P4) and Full-FP4 (P5)
        ax.axvspan(4.5, 5.35, color='#F3F5F8', alpha=0.85, zorder=0)
        ax.axvline(4.5, color='#999999', ls='--', lw=0.8, alpha=0.8, zorder=1)
        ax.text(2.0, 2.38, 'Near-term (P0--P4)', ha='center', va='top', fontsize=7.4, color='#555555')
        ax.text(4.95, 2.38, 'Full\nFP4', ha='center', va='top', fontsize=7.0, color='#555555')

        for rt in ratios:
            if rt == '1:2:4':
                continue
            vals = [sp[(rt, s)] for s in stages]
            st = STYLES.get(rt, dict(marker='o', ls='-', lw=1.5, ms=5.0))
            ax.plot(x, vals, color=PALETTE[rt], zorder=5 if rt == '1:4:8' else 4,
                    label=rt if idx == 0 else None, **st)

        # Clean callouts for peak P5 / key milestones without clutter
        y_148_p5 = sp[('1:4:8', 'P5')]
        y_1212_p5 = sp[('1:2:12', 'P5')]
        y_128_p5 = sp[('1:2:8', 'P5')]
        if idx in (0, 2):
            ax.annotate(f'{y_1212_p5:.2f}$\\times$', (5, y_1212_p5), xytext=(-32, -3),
                        textcoords='offset points', fontsize=7.2, fontweight='bold', color=PALETTE['1:2:12'])
            ax.annotate(f'{y_128_p5:.2f}$\\times$', (5, y_128_p5), xytext=(-32, -2),
                        textcoords='offset points', fontsize=7.2, fontweight='bold', color=PALETTE['1:2:8'])
            ax.annotate(f'{y_148_p5:.2f}$\\times$', (5, y_148_p5), xytext=(-30, -12),
                        textcoords='offset points', fontsize=7.2, fontweight='bold', color=PALETTE['1:4:8'])
        else:
            ax.annotate(f'{y_148_p5:.2f}$\\times$', (5, y_148_p5), xytext=(-26, 6),
                        textcoords='offset points', fontsize=7.4, fontweight='bold', color=PALETTE['1:4:8'])

        ax.set_xlim(-0.25, 5.35)
        ax.set_ylim(0.74, 2.45)
        ax.set_xticks(x)
        ax.set_xticklabels(stages, fontsize=8.4)
        ax.grid(True, axis='y', ls=':', alpha=0.35)
        ax.set_title(mname, fontsize=9.2, pad=5)
        ax.set_xlabel('Precision migration stage', fontsize=8.6)
        if idx == 0:
            ax.set_ylabel('Prefill speedup vs 1:2:4 ($\\times$)', fontsize=8.8)

    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc='lower center', ncol=6, frameon=False,
               fontsize=8.3, bbox_to_anchor=(0.5, -0.05))
    fig.tight_layout(rect=[0, 0.06, 1, 1], w_pad=0.6)
    _save(fig, out_dir, 'fig2_migration_curves')
    plt.close(fig)


def plot_fig3_pareto(base_dir: Path, out_dir: Path):
    """2x3 Balanced (Min Worst-Case Gap ★) vs Specialist (Pareto Frontier) strategy map."""
    scopes = [
        ('P0--P4', ['P0', 'P1', 'P2', 'P3', 'P4']),
        ('P0--P5', ['P0', 'P1', 'P2', 'P3', 'P4', 'P5']),
    ]
    tags = [['(a)', '(b)', '(c)'], ['(d)', '(e)', '(f)']]
    names = ['Qwen3-32B', 'Qwen4-35B-A3B', 'DeepSeek-V4.1']

    OFFSETS = {
        '1:2:4':  (-16, 7),
        '1:2:6':  (6, -3),
        '1:2:8':  (6, 5),
        '1:2:12': (6, 4),
        '1:4:4':  (6, -10),
        '1:4:8':  (7, -8),
    }

    fig, axes = plt.subplots(2, 3, figsize=(TEXT_WIDTH * 1.48, 5.35), sharex=False)

    for ri, (sname, stages) in enumerate(scopes):
        for ci, (_, folder) in enumerate(MODELS_3):
            ax = axes[ri, ci]
            ratios, sp = load_fixed_speedups(base_dir, folder)
            best_s = {s: max(sp[(rt, s)] for rt in ratios) for s in stages}
            mins = {rt: min(sp[(rt, s)] for s in stages) for rt in ratios}
            peaks = {rt: max(sp[(rt, s)] for s in stages) for rt in ratios}
            regrets = {rt: max(1.0 - sp[(rt, s)] / best_s[s] for s in stages) for rt in ratios}
            mm_rt = min(ratios, key=lambda rt: regrets[rt])

            x_hi = max(1.035, max(mins.values()) + 0.06)
            x_lo = min(0.76, min(mins.values()) - 0.04)
            ax.axvspan(0.90, x_hi, color='#EAF4EE', alpha=0.65, zorder=0)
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
                    s=125 if is_mm else (54 if is_p else 28),
                    marker='*' if is_mm else 'o',
                    color=PALETTE[rt],
                    edgecolors='#111111' if (is_mm or is_p) else 'none',
                    linewidths=0.8 if is_mm else 0.55,
                    alpha=1.0 if (is_mm or is_p) else 0.35,
                    zorder=6 if is_mm else (5 if is_p else 2),
                )
                if is_mm or is_p or rt == '1:4:8':
                    dx, dy = OFFSETS.get(rt, (6, 4))
                    if ri == 1 and ci == 0 and rt == '1:4:8':
                        dx, dy = (7, -3)
                    elif ri == 1 and ci == 2 and rt == '1:2:12':
                        dx, dy = (6, -4)
                    elif ri == 0 and ci == 2 and rt == '1:4:8':
                        dx, dy = (-36, -12)
                    elif ri == 1 and ci == 2 and rt == '1:4:8':
                        dx, dy = (-36, -12)
                    lbl = rt + ('*' if is_mm else '')
                    ax.annotate(
                        lbl, (x, y), xytext=(dx, dy), textcoords='offset points',
                        fontsize=7.3, fontweight='bold' if (is_mm or is_p) else 'normal',
                        color='#111111',
                    )

            ax.set_xlim(x_lo, x_hi)
            ymax = max(peaks.values()) * 1.09
            ax.set_ylim(0.95, max(1.45 if ri == 0 else 2.32, ymax))
            ax.grid(True, ls=':', alpha=0.3)
            ax.set_title(f'{tags[ri][ci]} {names[ci]} ({sname})', fontsize=9.0, pad=4)
            if ci == 0:
                ax.set_ylabel('Peak scenario speedup ($\\times$)', fontsize=8.8)
            if ri == 1:
                ax.set_xlabel('Worst-case floor speedup ($\\times$)', fontsize=8.8)
            if ri == 0 and ci == 0:
                ax.text(0.905, ax.get_ylim()[1] * 0.94, '$\\ge 90\\%$ floor', fontsize=7.0, color='#26796A')
                ax.text(0.805, ax.get_ylim()[1] * 0.94, '$\\ge 80\\%$', fontsize=7.0, color='#B56614')

    h_star = mlines.Line2D([], [], color='none', marker='*', markersize=9, markerfacecolor='#C98A12',
                           markeredgecolor='#111111', label='Balanced choice (smallest worst-case gap to best)')
    h_front = mlines.Line2D([], [], color='#2C3E50', lw=1.3, marker='o', markersize=5.5,
                            markerfacecolor='#2D6A9F', markeredgecolor='#111111',
                            label='Specialist Pareto frontier (highest peak at given floor)')
    fig.legend(handles=[h_star, h_front], loc='lower center', ncol=2, frameon=False,
               fontsize=8.2, bbox_to_anchor=(0.5, -0.03))
    fig.tight_layout(rect=[0, 0.04, 1, 1], h_pad=0.9, w_pad=0.75)
    _save(fig, out_dir, 'fig3_pareto_strategy')
    plt.close(fig)


def plot_fig4_alpha_gamma_minimax(base_dir: Path, out_dir: Path):
    """2x3 (alpha, gamma) robustness phase map with dominant-ratio win-share badges."""
    manifest = json.loads((base_dir / MODELS_3[0][1] / 'manifest.json').read_text())
    cfg = manifest['config']
    hw_name = manifest['input_files']['hardware']['name']
    chip = Chip(ROOT / 'area_model/hardware' / hw_name, cfg)
    area_scale = number(cfg.get('area_scale', '1.0'))
    power_scale = number(cfg.get('power_scale', '1.0'))
    ref_alpha = float(number(cfg['alpha']))
    ref_gamma = float(number(cfg.get('gamma', '0.65')))

    a_lo, a_hi, a_step = [float(x) for x in cfg['sweep']['alpha']]
    g_lo, g_hi, g_step = [float(x) for x in cfg['sweep']['gamma']]
    n_a = max(1, int(round((a_hi - a_lo) / a_step)))
    n_g = max(1, int(round((g_hi - g_lo) / g_step)))
    a_edges = np.linspace(a_lo, a_hi, n_a + 1)
    g_edges = np.linspace(g_lo, g_hi, n_g + 1)
    sub = 5

    sub_rates = {}
    for ai in range(n_a):
        a_pts = np.linspace(a_edges[ai] + a_step * 0.1, a_edges[ai + 1] - a_step * 0.1, sub)
        phys_list = [chip.counts(number(f'{a:.5f}'), area_scale) for a in a_pts]
        for gi in range(n_g):
            g_pts = np.linspace(g_edges[gi] + g_step * 0.1, g_edges[gi + 1] - g_step * 0.1, sub)
            sub_rates[(ai, gi)] = [
                chip.active(phys, power_scale, number(f'{g:.5f}')) * chip.rate
                for phys in phys_list for g in g_pts
            ]

    scopes = [
        ('P0--P4', ['P0', 'P1', 'P2', 'P3', 'P4']),
        ('P0--P5', ['P0', 'P1', 'P2', 'P3', 'P4', 'P5']),
    ]

    fig, axes = plt.subplots(2, 3, figsize=(TEXT_WIDTH * 1.34, 4.35), sharex=True, sharey=True)
    used = set()

    for ri, (sname, stages) in enumerate(scopes):
        for ci, (mname, folder) in enumerate(MODELS_3):
            ax = axes[ri, ci]
            work = load_weighted_work(base_dir, folder)
            demand = np.array([work[s] for s in stages])
            cell_wins = {}
            total_cells = n_a * n_g
            for gi in range(n_g):
                for ai in range(n_a):
                    votes = np.zeros(len(chip.ratios), dtype=int)
                    for rates in sub_rates[(ai, gi)]:
                        times = np.array([service_times(w, rates) for w in demand])
                        speedups = times[:, [chip.base]] / times
                        regrets = (1.0 - speedups / speedups.max(axis=1, keepdims=True)).max(axis=0)
                        votes[int(np.argmin(regrets))] += 1
                    w_rt = chip.ratios[int(np.argmax(votes))]
                    used.add(w_rt)
                    cell_wins[w_rt] = cell_wins.get(w_rt, 0) + 1
                    ax.add_patch(mpatches.Rectangle(
                        (a_edges[ai], g_edges[gi]), a_edges[ai + 1] - a_edges[ai], g_edges[gi + 1] - g_edges[gi],
                        facecolor=PALETTE[w_rt], edgecolor='white', lw=0.22,
                    ))
            top_rt = max(cell_wins, key=cell_wins.get)
            top_pct = cell_wins[top_rt] / total_cells * 100.0
            ax.axvline(ref_alpha, color='#111111', ls='--', lw=0.8, alpha=0.85)
            ax.axhline(ref_gamma, color='#111111', ls='--', lw=0.8, alpha=0.85)
            ax.scatter([ref_alpha], [ref_gamma], marker='*', s=55, color='white', edgecolors='#111111', lw=0.75, zorder=6)
            ax.text(a_lo + 0.008, g_lo + 0.015, f'{top_rt} ({top_pct:.1f}\\%)',
                    fontsize=7.6, fontweight='bold', color='#111111',
                    bbox=dict(boxstyle='round,pad=0.22', facecolor='white', edgecolor='#666666', alpha=0.90, lw=0.6),
                    zorder=7)
            ax.set_xlim(a_lo, a_hi)
            ax.set_ylim(g_lo, g_hi)
            ax.set_xticks([0.25, 0.35, 0.45])
            ax.set_yticks([0.50, 0.60, 0.65, 0.70, 0.80])
            if ri == 0:
                ax.set_title(mname, fontsize=8.8, pad=4)
            if ci == 0:
                ax.set_ylabel(f'{sname}  $\\gamma$', fontsize=9)
            if ri == 1:
                ax.set_xlabel('$\\alpha$', fontsize=9)

    ordered = [r for r in chip.ratios if r in used]
    handles = [mpatches.Patch(color=PALETTE[r], label=r) for r in ordered]
    fig.legend(handles=handles, loc='lower center', ncol=len(handles), frameon=False,
               fontsize=8.5, bbox_to_anchor=(0.5, -0.02))
    fig.tight_layout(rect=[0, 0.05, 1, 1], w_pad=0.5, h_pad=0.6)
    _save(fig, out_dir, 'fig4_alpha_gamma_minimax')
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results-dir', type=Path, default=RESULTS_ROOT / 'a0.327_g0.65_la1.0_lp1.0_dp6')
    args = parser.parse_args()
    base_dir = args.results_dir.resolve()
    out_dir = base_dir / 'multi_model_figures'
    out_dir.mkdir(parents=True, exist_ok=True)
    plot_fig1_hardware(base_dir, out_dir)
    plot_fig2_migration_curves(base_dir, out_dir)
    plot_fig3_pareto(base_dir, out_dir)
    plot_fig4_alpha_gamma_minimax(base_dir, out_dir)


if __name__ == '__main__':
    main()
