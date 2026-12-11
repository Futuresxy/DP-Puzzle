"""简洁版画图脚本：读取 run.py 输出的 fixed_scores.csv，画两张核心分析图。

1. speedup_curve.png : 各算力配比在 P0~P5 情景下的加速比折线图
2. pareto_strategy.png: 最差情景保底(80%/90%) vs 峰值加速比 帕累托选型图
"""

import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

# 给常见工业界配比固定配色，方便多模型对比。
COLORS = {
    '1:2:4':  '#7F8C8D',
    '1:2:6':  '#5DADE2',
    '1:2:8':  '#1F618D',
    '1:2:12': '#154360',
    '1:4:4':  '#E67E22',
    '1:4:8':  '#C0392B',
}
MARKERS = ['o', 's', '^', 'D', 'v', 'P']


def load_scores(csv_path: Path):
    """读取 fixed_scores.csv，整理出配比列表、情景列表和加速比字典。"""
    ratios, scenarios = [], []
    speedup = {}
    with csv_path.open(newline='') as f:
        for row in csv.DictReader(f):
            ratio, scene = row['ratio'], row['scenario']
            if scene == 'All':
                continue
            if ratio not in ratios:
                ratios.append(ratio)
            if scene not in scenarios:
                scenarios.append(scene)
            speedup[(ratio, scene)] = float(row['speedup'])
    return ratios, scenarios, speedup


def compute_metrics(ratios, scenarios, speedup):
    """计算每个配比的几何平均、最大后悔值、最差情景保底和峰值加速比。"""
    best_per_scene = {s: max(speedup[(r, s)] for r in ratios) for s in scenarios}
    metrics = {}
    for r in ratios:
        vals = [speedup[(r, s)] for s in scenarios]
        regrets = [1.0 - speedup[(r, s)] / best_per_scene[s] for s in scenarios]
        metrics[r] = {
            'geomean': float(np.exp(np.mean(np.log(vals)))),
            'max_regret': max(regrets),
            'min_sp': min(vals),
            'peak_sp': max(vals),
        }
    return metrics


def plot_speedup_curve(ratios, scenarios, speedup, title: str, out_path: Path):
    """画各算力配比在不同精度迁移情景下的加速比折线图。"""
    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    x = np.arange(len(scenarios))

    for i, r in enumerate(ratios):
        y = [speedup[(r, s)] for s in scenarios]
        style = '--' if r == '1:2:4' else '-'
        lw = 1.6 if r == '1:2:4' else 2.2
        ax.plot(
            x, y, linestyle=style, linewidth=lw,
            marker=MARKERS[i % len(MARKERS)], markersize=6,
            color=COLORS.get(r), label=r,
        )
        # 在最后一个点右侧标注配比和最终加速比，读图更直观。
        ax.text(x[-1] + 0.08, y[-1], f'{r} ({y[-1]:.2f}x)',
                va='center', fontsize=8.5, color=COLORS.get(r, '#333333'))

    ax.axhline(1.0, color='#999999', linestyle=':', linewidth=1.0)
    ax.set_xticks(x)
    ax.set_xticklabels(scenarios, fontsize=10)
    ax.set_xlim(-0.2, len(scenarios) - 0.1)
    ax.set_xlabel('Precision Migration Scenario', fontsize=10)
    ax.set_ylabel('Speedup vs Baseline (1:2:4)', fontsize=10)
    ax.set_title(f'{title} — Speedup Across Precision Scenarios', fontsize=11)
    ax.grid(True, linestyle='--', alpha=0.35)
    ax.legend(title='Compute Ratio', loc='upper left', frameon=True, fontsize=8.5)

    fig.tight_layout()
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


def plot_pareto_strategy(ratios, metrics, title: str, out_path: Path):
    """画最差情景保底 vs 峰值加速比散点图，标注 80%/90% 保底区和均衡型推荐。"""
    fig, ax = plt.subplots(figsize=(6.8, 4.5))

    # 背景色带：标注 80% 保底区与 90% 保底区。
    ax.axvspan(0.80, 0.90, color='#FEF9E7', alpha=0.7, label='80%–90% Floor Zone')
    ax.axvspan(0.90, 1.25, color='#EAFAF1', alpha=0.7, label='>=90% Floor Zone')
    ax.axvline(0.80, color='#D68910', linestyle='--', linewidth=1.2)
    ax.axvline(0.90, color='#1E8449', linestyle='--', linewidth=1.2)

    # 找出均衡型（最大后悔值最小）。
    balanced = min(ratios, key=lambda r: metrics[r]['max_regret'])

    for i, r in enumerate(ratios):
        m = metrics[r]
        is_bal = (r == balanced)
        ax.scatter(
            m['min_sp'], m['peak_sp'],
            s=140 if is_bal else 90,
            marker='*' if is_bal else MARKERS[i % len(MARKERS)],
            color=COLORS.get(r), edgecolors='#222222', linewidth=0.9, zorder=5,
        )
        tag = f"{r} (Minimax {m['max_regret']*100:.1f}%)" if is_bal else r
        if is_bal and m['min_sp'] > 1.02:
            xytext, ha = (-6, 8), 'right'
        else:
            xytext, ha = (6, 4), 'left'
        ax.annotate(
            tag, (m['min_sp'], m['peak_sp']),
            xytext=xytext, textcoords='offset points', fontsize=8.5, ha=ha,
            fontweight='bold' if is_bal else 'normal',
        )

    xs = [metrics[r]['min_sp'] for r in ratios]
    ax.set_xlim(min(0.75, min(xs) - 0.04), max(1.06, max(xs) + 0.08))
    ax.set_xlabel('Worst-Case Scenario Speedup (Floor)', fontsize=10)
    ax.set_ylabel('Peak Scenario Speedup', fontsize=10)
    ax.set_title(f'{title} — Floor vs Peak Trade-off (Pareto)', fontsize=11)
    ax.grid(True, linestyle='--', alpha=0.35)
    ax.legend(loc='upper right', fontsize=8.5)

    fig.tight_layout()
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('result_dir', type=Path, help='包含 fixed_scores.csv 的结果目录')
    parser.add_argument('--title', type=str, default='', help='图表标题前缀')
    args = parser.parse_args()

    result_dir = args.result_dir.resolve()
    title = args.title or result_dir.name
    ratios, scenarios, speedup = load_scores(result_dir / 'fixed_scores.csv')
    metrics = compute_metrics(ratios, scenarios, speedup)

    curve_path = result_dir / 'speedup_curve.png'
    pareto_path = result_dir / 'pareto_strategy.png'
    plot_speedup_curve(ratios, scenarios, speedup, title, curve_path)
    plot_pareto_strategy(ratios, metrics, title, pareto_path)
    print(f'Saved: {curve_path}')
    print(f'Saved: {pareto_path}')


if __name__ == '__main__':
    main()
