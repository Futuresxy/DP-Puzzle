"""Evaluation metrics (Time-Weighted, Geomean, Minimax Regret, Constrained Peak) and summary report."""
import numpy as np


def evaluate_ratios(chip, scores, stages):
    """Compute per-ratio robustness and specialist metrics across selected scenarios."""
    score_map = {(r['ratio'], r['scenario']): r for r in scores}
    best_per_stage = {
        s: max(score_map[(ratio, s)]['speedup'] for ratio in chip.ratios)
        for s in stages
    }
    metrics = {}
    for ratio in chip.ratios:
        sps = [score_map[(ratio, s)]['speedup'] for s in stages]
        geomean = float(np.exp(np.mean(np.log(sps))))
        regrets = {s: 1.0 - score_map[(ratio, s)]['speedup'] / best_per_stage[s] for s in stages}
        worst_stage = max(regrets, key=regrets.get)
        best_stage = max(stages, key=lambda s: score_map[(ratio, s)]['speedup'])
        min_stage = min(stages, key=lambda s: score_map[(ratio, s)]['speedup'])
        metrics[ratio] = dict(
            geomean=geomean,
            max_regret=regrets[worst_stage],
            worst_stage=worst_stage,
            best_stage=best_stage,
            best_speedup=score_map[(ratio, best_stage)]['speedup'],
            min_stage=min_stage,
            min_speedup=score_map[(ratio, min_stage)]['speedup'],
        )
    return score_map, metrics


def constrained_peak(chip_ratios, metrics, floor):
    """Return the ratio with highest peak speedup among candidates with min_speedup >= floor."""
    feasible = [r for r in chip_ratios if metrics[r]['min_speedup'] >= floor]
    if not feasible:
        return None
    return max(feasible, key=lambda r: metrics[r]['best_speedup'])


def write_summary(path, chip, hw, scores, cfg):
    """Write a human-readable Markdown summary of hardware throughput gains and scenario evaluation."""
    by_ratio = {r: {} for r in chip.ratios}
    for row in hw:
        by_ratio[row['ratio']][row['mode']] = row
    base_ratio = cfg['baseline']
    base_h = by_ratio[base_ratio]['BF16']['tflops']
    base_q = by_ratio[base_ratio]['MXFP8']['tflops']
    base_e = by_ratio[base_ratio]['MXFP4']['tflops']
    area_budget = hw[0]['area_budget_mm2']
    power_budget = hw[0]['core_power_budget_w']
    area_scale = cfg.get('area_scale', '1.0')
    power_scale = cfg.get('power_scale', cfg.get('beta', '1.0'))
    gamma = cfg.get('gamma', '1.0')

    lines = [
        '# DP-Puzzle DSE Summary Report',
        '',
        f"- **Baseline**: `{base_ratio}` ({chip.n0} cores, {chip.d} DP/core)",
        f"- **Fixed Budget**: `alpha={cfg['alpha']}`, `lambda_A={area_scale}` (area budget `{area_budget:.2f} mm²`); `gamma={gamma}`, `lambda_P={power_scale}` (core power budget `{power_budget:.2f} W`)",
        f"- **Scenarios**: {', '.join(cfg['scenarios'])} (length mode: `{cfg['fixed_lengths']}`)",
        '',
        '## 1. Hardware Effective Cores & Absolute Throughput (vs Baseline)',
        '',
        '| Ratio | Ext | Physical | Active (H/Q/E) | BF16 TFLOPS (Gain) | MXFP8 TFLOPS (Gain) | MXFP4 TFLOPS (Gain) |',
        '|---|---|---:|---:|---:|---:|---:|',
    ]
    for j, ratio in enumerate(chip.ratios):
        h, q, e = by_ratio[ratio]['BF16'], by_ratio[ratio]['MXFP8'], by_ratio[ratio]['MXFP4']
        lines.append(
            f"| `{ratio}` | {chip.ext_types[j]} | {h['physical']} | "
            f"{h['active']} / {q['active']} / {e['active']} | "
            f"{h['tflops']:.1f} ({h['tflops']/base_h:.2f}×) | "
            f"{q['tflops']:.1f} ({q['tflops']/base_q:.2f}×) | "
            f"{e['tflops']:.1f} ({e['tflops']/base_e:.2f}×) |"
        )

    only_stages = list(cfg['scenarios'])
    stages = [*only_stages, 'All']
    score_map, metrics = evaluate_ratios(chip, scores, only_stages)
    ordered = sorted((r for r in scores if r['scenario'] == 'All'), key=lambda r: r['rank'])

    lines.extend([
        '',
        '## 2. Workload Speedup & Multi-Scenario Evaluation (Ranked by `All`)',
        '',
        '| Rank | Ratio | Ext | ' + ' | '.join(stages) + ' | Geomean | Max Regret | Min Scene | Peak Scene |',
        '|---:|---|---|' + '|'.join(['---:'] * len(stages)) + '|---:|---:|---|---|',
    ])
    for r in ordered:
        ratio = r['ratio']
        ext = chip.ext_types[chip.ratios.index(ratio)]
        vals = ' | '.join(f"{score_map[(ratio, s)]['speedup']:.2f}×" for s in stages)
        m = metrics[ratio]
        lines.append(
            f"| {r['rank']} | `{ratio}` | {ext} | {vals} | "
            f"{m['geomean']:.2f}× | {m['max_regret']*100:.1f}% ({m['worst_stage']}) | "
            f"{m['min_stage']} ({m['min_speedup']:.2f}×) | "
            f"{m['best_stage']} ({m['best_speedup']:.2f}×) |"
        )

    robust_ratio = min(chip.ratios, key=lambda rt: metrics[rt]['max_regret'])
    rm = metrics[robust_ratio]
    peak_90 = constrained_peak(chip.ratios, metrics, 0.90)
    peak_80 = constrained_peak(chip.ratios, metrics, 0.80)
    lines.extend([
        '',
        '## 3. Architecture Decision Insights',
        '',
        f"- **Most Balanced / Robust (Minimax Regret)**: `{robust_ratio}` — "
        f"max regret **{rm['max_regret']*100:.1f}%** (worst in `{rm['worst_stage']}`), "
        f"Geomean **{rm['geomean']:.2f}×**, time-weighted `All` **{score_map[(robust_ratio, 'All')]['speedup']:.2f}×**.",
    ])
    if peak_90 is not None:
        m90 = metrics[peak_90]
        lines.append(
            f"- **Specialist with 90% Floor (min ≥ 0.90×)**: `{peak_90}` — "
            f"peak **{m90['best_speedup']:.2f}×** in `{m90['best_stage']}` "
            f"(min **{m90['min_speedup']:.2f}×** in `{m90['min_stage']}`)."
        )
    if peak_80 is not None and peak_80 != peak_90:
        m80 = metrics[peak_80]
        lines.append(
            f"- **Specialist with 80% Floor (min ≥ 0.80×)**: `{peak_80}` — "
            f"peak **{m80['best_speedup']:.2f}×** in `{m80['best_stage']}` "
            f"(min **{m80['min_speedup']:.2f}×** in `{m80['min_stage']}`)."
        )
    path.write_text('\n'.join(lines) + '\n')
