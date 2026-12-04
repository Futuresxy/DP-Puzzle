#!/usr/bin/env python3
"""Plot the measured N12 base dp_top DIMK area trade-off in the DP figure style."""

import argparse
import csv
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.with_name('H16Q32E64_area')))
from plot_area import CATEGORY_STYLE, SERIF_FONTS, figure_metadata, font_manager, plt, save_figure


SOURCE = ROOT / 'hw/dc_syn/records/dp_top_dimk_n12_1000mhz_20261204.csv'
OUTPUT = HERE / 'dp_top_dimk_n12_1000mhz_20261204.pdf'
BASE_COLOR = CATEGORY_STYLE['Mantissa & scale multiplication'][1]
TOP_COLOR = CATEGORY_STYLE['Alignment & shift delta'][1]


def draw(source, output):
    with source.open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    widths = [int(row['bf16_k']) for row in rows]
    if widths != [4, 8, 16, 32, 64]:
        raise ValueError('Expected five ordered BF16 DIMK points')
    positions = range(len(rows))
    totals = [float(row['area_um2']) for row in rows]
    group_area = [float(row['base_group_um2']) for row in rows]
    top_area = [total - grouped for total, grouped in zip(totals, group_area)]
    per_mac = [float(row['area_per_bf16_mac_per_cycle_um2']) for row in rows]

    plt.rcParams.update({'font.family': 'serif', 'font.serif': SERIF_FONTS, 'font.size': 11})
    font = font_manager.FontProperties(family=['serif']).get_name()
    fig, (left, right) = plt.subplots(1, 2, figsize=(8.2, 3.55))
    fig.subplots_adjust(left=.1, right=.96, bottom=.22, top=.75, wspace=.40)
    fig.text(.5, .97, 'DP area versus BF16 parallelism', ha='center', va='top', fontsize=17, fontweight='bold')
    fig.text(.5, .868, 'N12 TT, 0.7 V, 85 °C · 1.00 GHz target · L8, II=1', ha='center', fontsize=10.5)

    left.bar(positions, [value / 1000 for value in group_area], width=.68, color=BASE_COLOR, label='Base groups')
    left.bar(positions, [value / 1000 for value in top_area],
             bottom=[value / 1000 for value in group_area], width=.68, color=TOP_COLOR, label='DP top & C')
    left.legend(frameon=False, loc='upper left', fontsize=9)
    left.set_ylim(0, max(totals) / 1000 * 1.17)
    left.set_ylabel('Standard-cell area (10³ µm²)')
    for x, total, row in zip(positions, totals, rows):
        label = f'{total / 1000:.1f}' if row['flow_pass'] == 'True' else f'{total / 1000:.1f}*'
        left.annotate(label, (x, total / 1000), xytext=(0, 4), textcoords='offset points', ha='center', fontsize=9)

    right.plot(positions, per_mac, color=BASE_COLOR, linewidth=1.3)
    for x, cost, row in zip(positions, per_mac, rows):
        face = BASE_COLOR if row['flow_pass'] == 'True' else 'white'
        right.plot(x, cost, marker='o', color=BASE_COLOR, markerfacecolor=face, markersize=5)
    span = max(per_mac) - min(per_mac)
    right.set_ylim(min(per_mac) - max(span * .22, 10), max(per_mac) + max(span * .18, 10))
    right.set_ylabel('Area per BF16 MAC/cycle (µm²)')
    for axis in (left, right):
        axis.set_xticks(list(positions), [str(k) for k in widths])
        axis.set_xlabel('Native BF16 K')
        axis.spines[['top', 'right']].set_visible(False)
        axis.set_axisbelow(True)
        axis.grid(axis='y', color='#E6E6E6', linewidth=.8)
    note = 'Full-mode groups retain multi-precision hardware. Standard-cell area before CTS and routing.'
    if any(row['flow_pass'] != 'True' for row in rows):
        note = '* and open markers indicate a mapped point that missed a 1.00 GHz acceptance check.'
    fig.text(.5, .032, note, ha='center', fontsize=9)
    output.parent.mkdir(parents=True, exist_ok=True)
    metadata = {'Title': 'DP area versus BF16 parallelism', 'Subject': figure_metadata(source, font)['Description']}
    save_figure(fig, output, 600, metadata)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=SOURCE)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    args = parser.parse_args()
    draw(args.data, args.output)
