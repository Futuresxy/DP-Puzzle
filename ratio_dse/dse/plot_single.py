"""Single-model DAC 2027 publication figures saved directly to `<result_dir>/out/`.

Generates 3 complementary figures for any model run:
  1. scenario_heatmap.{pdf,png}:   Per-scenario speedup heatmap + unified GM and Max-Regret columns.
  2. pareto_strategy.{pdf,png}:    Worst-case floor (80%/90% zones) vs peak speedup Pareto frontier.
  3. alpha_beta_minimax.{pdf,png}: 2D (alpha, beta) Minimax-Regret sensitivity phase map.
"""
import csv
from pathlib import Path

import numpy as np

from area_model.chip import Chip, number, service_times
from figure_style import TEXT_WIDTH, configure

configure(Path('/tmp/mpl-dp-puzzle'))
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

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


def _color(ratio, idx):
    if ratio in PALETTE:
        return PALETTE[ratio]
    fallback = ['#3572A5', '#D97B29', '#26796A', '#7F5AA2', '#B5521C', '#6B7280']
    return fallback[idx % len(fallback)]


def _save(fig, out_dir: Path, stem: str):
    out_dir.mkdir(parents=True, exist_ok=True)
    for ext in ('pdf', 'png'):
        fig.savefig(out_dir / f'{stem}.{ext}', dpi=220, bbox_inches='tight', pad_inches=0.04)


def _scopes(stages):
    """Build evaluation scopes: if P5 is present alongside earlier stages, show both near-term (excl. P5) and full."""
    if 'P5' in stages and len(stages) >= 3:
        near = [s for s in stages if s != 'P5']
        return [(f'{near[0]}--{near[-1]} (Excl. Full-FP4)', near),
                (f'{stages[0]}--{stages[-1]} (Full)', list(stages))]
    label = stages[0] if len(stages) == 1 else f'{stages[0]}--{stages[-1]}'
    return [(label, list(stages))]


def _plot_heatmap(ratios, sp, stages, out_dir: Path):
    mat_s = np.array([[sp[(rt, s)] for s in stages] for rt in ratios])
    gm = np.exp(np.mean(np.log(mat_s), axis=1))

    has_split = ('P5' in stages and len(stages) >= 3)
    if has_split:
        near_idx = [i for i, s in enumerate(stages) if s != 'P5']
        r_near = (1.0 - mat_s[:, near_idx] / mat_s[:, near_idx].max(axis=0, keepdims=True)).max(axis=1) * 100.0
        r_full = (1.0 - mat_s / mat_s.max(axis=0, keepdims=True)).max(axis=1) * 100.0
        reg_block = np.column_stack([r_near, r_full])
        reg_labels = ['R4\\%', 'R5\\%']
    else:
        r_full = (1.0 - mat_s / mat_s.max(axis=0, keepdims=True)).max(axis=1) * 100.0
        reg_block = r_full[:, None]
        reg_labels = ['Reg\\%']

    sp_block = np.column_stack([mat_s, gm])
    n_sp = sp_block.shape[1]
    n_reg = reg_block.shape[1]
    col_labels = [*stages, 'GM', *reg_labels]

    fig, ax = plt.subplots(figsize=(max(TEXT_WIDTH * 0.78, 0.58 * len(col_labels)), 0.34 * len(ratios) + 1.0))
    norm_sp = matplotlib.colors.TwoSlopeNorm(vmin=0.60, vcenter=1.00, vmax=max(1.50, float(mat_s.max())))
    norm_reg = matplotlib.colors.Normalize(vmin=5.0, vmax=55.0)

    im = ax.imshow(sp_block, cmap=plt.cm.RdBu, norm=norm_sp, aspect='auto',
                   extent=[-0.5, n_sp - 0.5, len(ratios) - 0.5, -0.5])
    ax.imshow(reg_block, cmap=plt.cm.YlOrRd, norm=norm_reg, aspect='auto',
              extent=[n_sp - 0.5, n_sp + n_reg - 0.5, len(ratios) - 0.5, -0.5])

    ax.axvline(len(stages) - 0.5, color='white', lw=2.2)
    ax.axvline(n_sp - 0.5, color='white', lw=1.2)

    best_sp = sp_block.max(axis=0)
    best_reg = reg_block.min(axis=0)
    for i in range(len(ratios)):
        for j in range(n_sp):
            v = sp_block[i, j]
            is_b = np.isclose(v, best_sp[j], atol=1e-4)
            c = 'white' if (v < 0.74 or v > 1.52) else '#111111'
            ax.text(j, i, f'{v:.2f}', ha='center', va='center', fontsize=7.6,
                    fontweight='bold' if is_b else 'normal', color=c)
            if is_b:
                ax.add_patch(mpatches.Rectangle((j - 0.47, i - 0.47), 0.94, 0.94,
                                                fill=False, edgecolor='#111111', lw=1.15))
        for k in range(n_reg):
            j = n_sp + k
            v = reg_block[i, k]
            is_b = np.isclose(v, best_reg[k], atol=1e-3)
            c = 'white' if v > 38.0 else '#111111'
            ax.text(j, i, f'{v:.0f}', ha='center', va='center', fontsize=7.6,
                    fontweight='bold' if is_b else 'normal', color=c)
            if is_b:
                ax.add_patch(mpatches.Rectangle((j - 0.47, i - 0.47), 0.94, 0.94,
                                                fill=False, edgecolor='#111111', lw=1.15))

    ax.set_xlim(-0.5, n_sp + n_reg - 0.5)
    ax.set_xticks(np.arange(len(col_labels)))
    ax.set_xticklabels(col_labels, fontsize=8.4)
    ax.set_yticks(np.arange(len(ratios)))
    ax.set_yticklabels(ratios, fontsize=8.6)
    cbar = fig.colorbar(im, ax=ax, orientation='horizontal', fraction=0.055, pad=0.14, aspect=36)
    cbar.set_label('Speedup vs baseline ($\\times$)  [GM = geomean; Reg\\% = Max Regret, lower is better]', fontsize=8.0)
    fig.tight_layout()
    _save(fig, out_dir, 'scenario_heatmap')
    plt.close(fig)


def _plot_pareto(ratios, sp, stages, out_dir: Path):
    scopes = _scopes(stages)
    n_panels = len(scopes)
    fig, axes = plt.subplots(1, n_panels, figsize=(TEXT_WIDTH * (0.62 * n_panels + 0.12), 3.35), sharey=False)
    if n_panels == 1:
        axes = [axes]
    tags = ['(a)', '(b)']

    for pi, (sname, st_list) in enumerate(scopes):
        ax = axes[pi]
        best_s = {s: max(sp[(rt, s)] for rt in ratios) for s in st_list}
        mins = {rt: min(sp[(rt, s)] for s in st_list) for rt in ratios}
        peaks = {rt: max(sp[(rt, s)] for s in st_list) for rt in ratios}
        regrets = {rt: max(1.0 - sp[(rt, s)] / best_s[s] for s in st_list) for rt in ratios}
        mm_rt = min(ratios, key=lambda rt: regrets[rt])

        ax.axvspan(0.90, 1.04, color='#EAF4EE', alpha=0.68, zorder=0)
        ax.axvspan(0.80, 0.90, color='#FDF4E7', alpha=0.58, zorder=0)
        ax.axvline(0.90, color='#26796A', ls='--', lw=0.9, alpha=0.85, zorder=1)
        ax.axvline(0.80, color='#CF7F22', ls=':', lw=1.0, alpha=0.9, zorder=1)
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

        ymax = max(1.30, max(peaks.values()) * 1.07)
        for idx, rt in enumerate(ratios):
            x, y = mins[rt], peaks[rt]
            is_mm, is_p = (rt == mm_rt), (rt in pareto)
            ax.scatter(
                x, y,
                s=115 if is_mm else (54 if is_p else 28),
                marker='*' if is_mm else 'o',
                color=_color(rt, idx),
                edgecolors='#111111' if (is_mm or is_p) else 'none',
                linewidths=0.75 if is_mm else 0.55,
                alpha=1.0 if (is_mm or is_p) else 0.35,
                zorder=6 if is_mm else (5 if is_p else 2),
            )
            if is_mm or is_p or rt == '1:4:8':
                dx = -28 if x > 0.96 else 6
                dy = 6 if (idx % 2 == 0) else -10
                ax.annotate(
                    rt + ('*' if is_mm else ''), (x, y), xytext=(dx, dy),
                    textcoords='offset points', fontsize=7.6,
                    fontweight='bold' if (is_mm or is_p) else 'normal', color='#111111',
                )

        ax.set_xlim(min(0.55, min(mins.values()) - 0.04), 1.035)
        ax.set_ylim(0.94, ymax)
        ax.grid(True, ls=':', alpha=0.3)
        ax.set_title(f'{tags[pi]} {sname}', fontsize=9.2, pad=5)
        ax.set_xlabel('Worst-case floor speedup ($\\times$)', fontsize=8.8)
        if pi == 0:
            ax.set_ylabel('Peak scenario speedup ($\\times$)', fontsize=8.8)
            ax.text(0.905, ymax * 0.96, '$\\ge 90\\%$', fontsize=7.3, color='#26796A')
            ax.text(0.805, ymax * 0.96, '$\\ge 80\\%$', fontsize=7.3, color='#B56614')

    fig.tight_layout(w_pad=0.9)
    _save(fig, out_dir, 'pareto_strategy')
    plt.close(fig)


def _plot_sensitivity(chip: Chip, work_by_stage: dict, stages, cfg, out_dir: Path):
    scopes = _scopes(stages)
    n_panels = len(scopes)
    a_lo, a_hi, a_step = [float(x) for x in cfg['sweep']['alpha']]
    sweep_gamma = 'gamma' in cfg['sweep']
    y_key = 'gamma' if sweep_gamma else 'beta'
    y_lo, y_hi, y_step = [float(x) for x in cfg['sweep'][y_key]]
    area_scale = number(cfg.get('area_scale', '1'))
    power_scale = number(cfg.get('power_scale', cfg.get('beta', '1')))
    gamma_ref = number(cfg.get('gamma', '1'))

    n_a = max(1, int(round((a_hi - a_lo) / a_step)))
    n_y = max(1, int(round((y_hi - y_lo) / y_step)))
    a_edges = np.linspace(a_lo, a_hi, n_a + 1)
    y_edges = np.linspace(y_lo, y_hi, n_y + 1)
    sub = 3  # 3x3 sub-cell majority voting keeps runtime fast and smooth

    sub_rates = {}
    for ai in range(n_a):
        a_pts = np.linspace(a_edges[ai] + a_step * 0.15, a_edges[ai + 1] - a_step * 0.15, sub)
        phys_list = [chip.counts(number(f'{a:.5f}'), area_scale) for a in a_pts]
        for yi in range(n_y):
            y_pts = np.linspace(y_edges[yi] + y_step * 0.15, y_edges[yi + 1] - y_step * 0.15, sub)
            if sweep_gamma:
                sub_rates[(ai, yi)] = [
                    chip.active(phys, power_scale, number(f'{g:.5f}')) * chip.rate
                    for phys in phys_list for g in y_pts
                ]
            else:
                sub_rates[(ai, yi)] = [
                    chip.active(phys, number(f'{b:.5f}'), gamma_ref) * chip.rate
                    for phys in phys_list for b in y_pts
                ]

    fig, axes = plt.subplots(1, n_panels, figsize=(TEXT_WIDTH * (0.55 * n_panels + 0.1), 3.35), sharey=True)
    if n_panels == 1:
        axes = [axes]
    tags = ['(a)', '(b)']
    used = set()
    ref_alpha = float(number(cfg['alpha']))
    ref_y = float(gamma_ref if sweep_gamma else power_scale)

    for pi, (sname, st_list) in enumerate(scopes):
        ax = axes[pi]
        demand = np.array([work_by_stage[s] for s in st_list])
        for yi in range(n_y):
            for ai in range(n_a):
                votes = np.zeros(len(chip.ratios), dtype=int)
                for rates in sub_rates[(ai, yi)]:
                    times = np.array([service_times(w, rates) for w in demand])
                    speedups = times[:, [chip.base]] / times
                    regrets = (1.0 - speedups / speedups.max(axis=1, keepdims=True)).max(axis=0)
                    votes[int(np.argmin(regrets))] += 1
                w_idx = int(np.argmax(votes))
                w_rt = chip.ratios[w_idx]
                used.add(w_rt)
                ax.add_patch(mpatches.Rectangle(
                    (a_edges[ai], y_edges[yi]), a_edges[ai + 1] - a_edges[ai], y_edges[yi + 1] - y_edges[yi],
                    facecolor=_color(w_rt, w_idx), edgecolor='white', lw=0.25,
                ))
        if a_lo <= ref_alpha <= a_hi:
            ax.axvline(ref_alpha, color='#111111', ls='--', lw=0.85, alpha=0.85)
        if y_lo <= ref_y <= y_hi:
            ax.axhline(ref_y, color='#111111', ls='--', lw=0.85, alpha=0.85)
        if a_lo <= ref_alpha <= a_hi and y_lo <= ref_y <= y_hi:
            ax.scatter([ref_alpha], [ref_y], marker='*', s=65, color='white', edgecolors='#111111', lw=0.8, zorder=6)
        ax.set_xlim(a_lo, a_hi)
        ax.set_ylim(y_lo, y_hi)
        ax.set_xlabel('$\\alpha$', fontsize=9)
        ax.set_title(f'{tags[pi]} {sname}', fontsize=9.2, pad=5)
        if pi == 0:
            ax.set_ylabel('$\\gamma$' if sweep_gamma else '$\\beta$', fontsize=9)

    ordered = [r for r in chip.ratios if r in used]
    handles = [mpatches.Patch(color=_color(r, chip.ratios.index(r)), label=r) for r in ordered]
    fig.legend(handles=handles, loc='lower center', ncol=min(len(handles), 6), frameon=False,
               fontsize=8.2, bbox_to_anchor=(0.5, -0.04))
    fig.tight_layout(rect=[0, 0.06, 1, 1], w_pad=0.7)
    _save(fig, out_dir, 'alpha_gamma_minimax' if sweep_gamma else 'alpha_beta_minimax')
    plt.close(fig)


def render_single(chip: Chip, scores, work_by_stage: dict, cfg: dict, out_dir: Path):
    """Render all 3 single-model figures into `out_dir` (typically `<result_dir>/out`)."""
    stages = list(cfg['scenarios'])
    sp = {(r['ratio'], r['scenario']): float(r['speedup']) for r in scores if r['scenario'] in stages}
    _plot_heatmap(chip.ratios, sp, stages, out_dir)
    _plot_pareto(chip.ratios, sp, stages, out_dir)
    _plot_sensitivity(chip, work_by_stage, stages, cfg, out_dir)
