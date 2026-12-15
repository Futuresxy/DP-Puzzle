"""由同一批次的 CSV 和 run_meta.json 生成 300 dpi PNG 和矢量 PDF。"""
import argparse
import csv
import json
from math import ceil
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import MaxNLocator
import numpy as np


STYLES = {
    '1:2:4': ('#657173', 'o'), '1:2:6': ('#4399CE', 's'),
    '1:2:8': ('#1B5790', '^'), '1:2:12': ('#0B2545', 'D'),
    '1:2:16': ('#008478', 'h'), '1:4:4': ('#D98221', 'v'),
    '1:6:4': ('#BF5322', '<'), '1:8:4': ('#874329', '>'),
    '1:4:8': ('#C12F3E', 'P'), '1:6:12': ('#7954A8', 'X'),
    '1:8:16': ('#AF237A', '*'),
}
DOTTED = (0, (1.4, 1.9))


def read_csv(path):
    with path.open(newline='') as stream:
        return list(csv.DictReader(stream))


def save(fig, path):
    for ext in ('.png', '.pdf'):
        fig.savefig(path.with_suffix(ext), bbox_inches='tight', pad_inches=.1, dpi=300)
    plt.close(fig)


def plot_hardware(meta, rows):
    ratios = meta['ratios']
    modes = list(dict.fromkeys(r['mode'] for r in rows))
    data = {(r['ratio'], r['mode']): r for r in rows}
    y = np.arange(len(ratios))
    physical = [int(data[r, modes[0]]['physical']) for r in ratios]
    fig, (left, right) = plt.subplots(1, 2, figsize=(13.5, 1.5 + .49 * len(y)), sharey=True,
                                      gridspec_kw={'width_ratios': [1, 1.66]})
    fig.subplots_adjust(left=.07, right=.99, top=.87, bottom=.105, wspace=.075)
    left.barh(y, physical, height=.65, color='#e4eff7', edgecolor='#92acbf', lw=.65)
    left.set_yticks(y, ratios)
    left.set_ylim(len(y) - .4, -.6)
    left.set_xlim(0, max(physical) * 1.12)
    left.set_title('(a)  Physical and active cores', pad=9)
    left.set_xlabel('Core count')
    for i, count in enumerate(physical):
        left.text(count + max(physical) * .03, i, str(count), va='center')
    keys = [Patch(facecolor='#e4eff7', edgecolor='#92acbf', label='Physical cores')]
    colors = ['#2c5d8a', '#c57219', '#7d569e']
    xmax = max(float(r['area_only_gain']) for r in rows)
    for p, mode in enumerate(modes):
        color, marker = colors[p], 'os^'[p]
        active = [int(data[r, mode]['active']) for r in ratios]
        left.hlines(y + (p - 1) * .19, active, physical, color=color, lw=1, ls=':')
        left.scatter(active, y + (p - 1) * .19, marker=marker, color=color, s=36,
                     edgecolor='white', lw=.45, zorder=3)
        base_rate = float(data[meta['baseline'], mode]['tflops'])
        keys.append(Line2D([], [], color=color, marker=marker,
                           label=f'{mode} (base {base_rate:.1f} TFLOP/s)'))
        for i, ratio in enumerate(ratios):
            row = data[ratio, mode]
            budget, area = float(row['budget_gain']), float(row['area_only_gain'])
            pos = i + (p - 1) * .256
            right.barh(pos, area, height=.22, color=color, alpha=.2)
            right.barh(pos, budget, height=.22, color=color)
            label = f'{budget:.2f}×' + (f' ({area:.2f}×)' if area - budget > .001 else '')
            right.text(area + .012 * xmax, pos, label, va='center', fontsize=10.1, color='#202f40')
    right.axvline(1, color='#374b58', ls='--', lw=.8, zorder=0)
    right.set_xlim(0, 1.29 * xmax)
    right.set_title('(b)  Throughput under area and power budgets', pad=9)
    right.set_xlabel(f"Throughput relative to {meta['baseline']} in the same precision (×)")
    keys.append(Patch(color='#ced6df', label='Area only (in parentheses)'))
    for ax in (left, right):
        ax.grid(True, axis='x', ls=':', color='#c6d3d7', lw=.6)
        ax.tick_params(axis='y', length=0, pad=7)
    fig.legend(handles=keys, loc='upper center', ncol=5, fontsize=10.8, columnspacing=1.25)
    return fig


def label_positions(values, low, high):
    """保持终点顺序，先向上分散重叠标签，再从顶端向下收回越界标签。"""
    gap = (high - low) * min(.066, .94 / len(values))
    pos = []
    for value in values:
        pos.append(max(value, pos[-1] + gap if pos else low + gap / 2))
    pos[-1] = min(pos[-1], high - gap / 2)
    for i in range(len(pos) - 2, -1, -1):
        pos[i] = min(pos[i], pos[i + 1] - gap)
    return pos


def plot_model(meta, model, scores):
    ratios, recipes, contexts = meta['ratios'], meta['recipes'], meta['contexts']
    sweep = len(contexts) > 6 or (len(recipes) == 1 and len(contexts) > 1)
    panels = recipes if sweep else contexts
    if sweep:
        points = [contexts[i] for i in np.argsort(meta['lengths'])]
        x = np.sort(meta['lengths']) / 1024
    else:
        points = recipes
        x = np.arange(len(points))
    styles = {}
    for i, ratio in enumerate(ratios):
        color, marker = STYLES.get(ratio, (f'C{i % 10}', 'o'))
        styles[ratio] = dict(color=color, marker=marker, lw=1.55, mec='white', mew=.4,
                             ls='--' if ratio == meta['baseline'] else '-', ms=8 if marker == '*' else 5.8)
    # 所有模型统一纵轴。任意上下文长度按每行最多三幅子图排版。
    cols = min(3, len(panels))
    rows = ceil(len(panels) / cols)
    width = max(6 * cols, 9.6)
    legend_cols = min(len(ratios) + 1, int(width / 1.45))
    legend_height = .29 * ceil((len(ratios) + 1) / legend_cols) + .54
    height = legend_height + rows * max(4.2, .32 * len(ratios))
    fig, axes = plt.subplots(rows, cols, squeeze=False, sharey=True, figsize=(width, height))
    fig.subplots_adjust(left=.78 / width, right=.994, top=1 - legend_height / height,
                        bottom=.68 / height, wspace=.074, hspace=.38)
    handles = [Line2D([], [], **styles[r], label=r) for r in ratios]
    handles.append(Line2D([], [], color='#56636b', lw=1.3, ls=DOTTED, label='No K padding'))
    fig.legend(handles=handles, loc='upper center', ncol=legend_cols, fontsize=10.7,
               handlelength=1.9, handletextpad=.4, columnspacing=1.32, edgecolor='#ced4d7')
    speeds = [float(s[field]) for s in scores for field in ('speedup_padded', 'speedup_ideal')]
    margin = max(.075, (max(speeds) - min(speeds)) * .055)
    low, high = max(0, min(speeds) - margin), max(speeds) + margin
    table = {(s['context'], s['recipe'], s['ratio']): s for s in scores if s['model'] == model['name']}
    dx = max(1 / 1024, x[-1] - x[0]) / 5
    for i, ax in enumerate(axes.flat):
        if i >= len(panels):
            ax.set_visible(False)
            continue
        panel = panels[i]
        if sweep:
            title = panel
            native = model['native_context'] / 1024
            if x[-1] > native:
                extension = model['context_modes'][meta['lengths'].index(max(meta['lengths']))]
                title += f'  ·  {extension} above {native:g}K'
                if x[0] < native:
                    ax.axvline(native, lw=.85, ls='--', color='#435567')
            ax.set_xlabel('Prefill length (1K = 1,024 tokens)')
            if len(x) <= 7 and np.min(np.diff(x)) > .08 * (x[-1] - x[0]):
                ax.set_xticks(x, points)
            else:
                ticks = MaxNLocator(nbins=6).tick_values(x[0], x[-1])
                middle = ticks[(ticks > x[0] + .6 * dx) & (ticks < x[-1] - .6 * dx)]
                ax.set_xticks([x[0], *middle, x[-1]], [points[0], *(f'{v:g}K' for v in middle), points[-1]])
        else:
            extension = model['context_modes'][i]
            title = 'Prefill ' + panel + (f' ({extension})' if extension != 'native' else '')
            ax.set_xticks(x, points)
            ax.set_xlabel('Quantization recipe')
        ax.set_title(f"{model['name']}  ·  {title}", pad=9, fontsize=13.3)
        ax.set_xlim(x[0] - (.19 if len(x) > 1 else 1) * dx, x[-1] + 2.12 * dx)
        ax.set_ylim(low, high)
        if i % cols == 0:
            ax.set_ylabel(f"Speedup vs {meta['baseline']} (×)")
        ax.grid(True, ls=':', lw=.63, color='#c8ced1')
        ends = []
        for ratio in ratios:
            data = [table[point, panel, ratio] if sweep else table[panel, point, ratio] for point in points]
            actual = [float(r['speedup_padded']) for r in data]
            ideal = [float(r['speedup_ideal']) for r in data]
            ax.plot(x, ideal, color=styles[ratio]['color'], ls=DOTTED, lw=1.2, alpha=.65, zorder=1)
            ax.plot(x, actual, **styles[ratio], markevery=max(1, len(x) // 10), zorder=3)
            ends.append((actual[-1], ratio))
        ends.sort()
        labels = label_positions([s for s, _ in ends], low, high)
        for (value, ratio), pos in zip(ends, labels):
            color = styles[ratio]['color']
            ax.plot(x[-1] + dx * np.array([.07, .32, .37]), [value, pos, pos], lw=.7, color=color)
            ax.text(x[-1] + dx * .42, pos, f'{ratio} ({value:.3f}×)', color=color,
                    va='center', fontsize=10.1, bbox=dict(facecolor='white', edgecolor='none', pad=.1))
    return fig


def plot(directory):
    meta = json.loads((directory / 'run_meta.json').read_text())
    scores = read_csv(directory / 'operator_scores.csv')
    with plt.rc_context({'font.family': 'serif', 'font.size': 11.5, 'pdf.fonttype': 42,
                         'font.serif': ['Times New Roman', 'Liberation Serif', 'DejaVu Serif'],
                         'axes.spines.right': False, 'axes.spines.top': False, 'axes.axisbelow': True}):
        save(plot_hardware(meta, read_csv(directory / 'hardware_effective.csv')),
             directory / 'hardware_effective')
        for model in meta['models']:
            save(plot_model(meta, model, scores), directory / (model['slug'] + '_speedup_by_context'))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--result-dir', type=Path, required=True)
    plot(parser.parse_args().result_dir)
