"""从各个情景的加速比计算选型指标，并生成 Markdown 报告。"""
import numpy as np


def evaluate_ratios(chip, scores, stages):
    """按配比计算几何平均、最大遗憾、最差加速比和峰值加速比。"""
    score_map = {}
    for row in scores:
        # 元组 (配比, 情景) 作键，以便直接取到一条加速比记录。
        key = (row['ratio'], row['scenario'])
        score_map[key] = row

    # 每个情景各有一个最快候选。它是这一情景的遗憾参照。
    best_per_stage = {}
    for scenario in stages:
        speedups = [score_map[ratio, scenario]['speedup'] for ratio in chip.ratios]
        best_per_stage[scenario] = max(speedups)

    metrics = {}
    for ratio in chip.ratios:
        speedups = {}
        regrets = {}
        scenario_speedups = []
        for scenario in stages:
            speedup = score_map[ratio, scenario]['speedup']
            speedups[scenario] = speedup
            scenario_speedups.append(speedup)
            regrets[scenario] = 1.0 - speedup / best_per_stage[scenario]

        # 几何平均等于先求对数的平均值，再求指数。
        geomean = float(np.exp(np.mean(np.log(scenario_speedups))))
        worst_stage = max(regrets, key=regrets.get)
        best_stage = max(speedups, key=speedups.get)
        min_stage = min(speedups, key=speedups.get)
        metrics[ratio] = {
            'geomean': geomean,
            'max_regret': regrets[worst_stage],
            'worst_stage': worst_stage,
            'best_stage': best_stage,
            'best_speedup': speedups[best_stage],
            'min_stage': min_stage,
            'min_speedup': speedups[min_stage],
        }
    return score_map, metrics


def constrained_peak(chip_ratios, metrics, floor):
    """一技之长型。最差情景先达标，再选最好情景加速比最高的配比。"""
    best_ratio = None
    for ratio in chip_ratios:
        if metrics[ratio]['min_speedup'] >= floor:
            if best_ratio is None or metrics[ratio]['best_speedup'] > metrics[best_ratio]['best_speedup']:
                best_ratio = ratio
    # 并列时保留先读到的配比，与候选表顺序一致。
    return best_ratio


def write_summary(path, chip, hw, scores, cfg):
    """把已算好的硬件、加速比和选型指标写成 Markdown。"""
    # 建立 配比 -> 精度 -> 硬件记录 的查找表。
    by_ratio = {ratio: {} for ratio in chip.ratios}
    for row in hw:
        by_ratio[row['ratio']][row['mode']] = row
    base_ratio = cfg['baseline']
    base_h = by_ratio[base_ratio]['BF16']['tflops']
    base_q = by_ratio[base_ratio]['MXFP8']['tflops']
    base_e = by_ratio[base_ratio]['MXFP4']['tflops']
    area_budget = hw[0]['area_budget_mm2']
    power_budget = hw[0]['core_power_budget_w']
    area_scale = cfg.get('area_scale', '1.0')
    power_scale = cfg.get('power_scale', '1.0')
    beta = cfg.get('beta', cfg.get('gamma', '1.0'))

    lines = [
        '# DP-Puzzle DSE Summary Report',
        '',
        f"- **Baseline**: `{base_ratio}` ({chip.n0} cores, {chip.d} DP/core)",
        f"- **Fixed Budget**: `alpha={cfg['alpha']}`, `lambda_A={area_scale}` (area budget `{area_budget:.2f} mm²`); `beta={beta}`, `lambda_P={power_scale}` (core power budget `{power_budget:.2f} W`)",
        f"- **Scenarios**: {', '.join(cfg['scenarios'])}",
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

    # All 用于显示平均时间排序。最优、最差和遗憾只在实际情景间比较。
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

    # 均衡型在所有配比中选择最大遗憾最小者。
    robust_ratio = min(chip.ratios, key=lambda ratio: metrics[ratio]['max_regret'])
    rm = metrics[robust_ratio]
    # 两种保底门槛都用相对 1:2:4 的加速比。若推荐相同，报告只显示一次。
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
