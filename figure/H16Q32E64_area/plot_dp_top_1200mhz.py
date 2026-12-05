#!/usr/bin/env python3
"""Render both dp_top area views using the shared academic DP figure style."""

import argparse
import csv
from pathlib import Path

from plot_area import (
    CATEGORY_STYLE, SERIF_FONTS, donut, figure_metadata, font_manager, plt, save_figure, values_for,
)


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / 'hw/lab/dp_top_area_breakdown/2026-12-04-v1/data.csv'
OUTPUT = HERE / 'out/dp_top_1200mhz_area_breakdown.pdf'
STYLE_KEYS = {
    'multiply': 'Mantissa & scale multiplication',
    'accumulate': 'SOP accumulation',
    'align': 'Alignment & shift delta',
    'unpack': 'Data unpacking',
    'fp32': 'LZD, normalization & rounding',
    'others': 'Others',
}


def draw(source, output):
    with source.open(newline='', encoding='utf-8') as stream:
        entries = list(csv.DictReader(stream))
    rows = {row['category']: row for row in entries}
    if len(entries) != len(STYLE_KEYS) or rows.keys() != STYLE_KEYS.keys():
        raise ValueError('Expected the six functional categories')
    ordered = [rows[key] for key in STYLE_KEYS]
    labels, colors = zip(*(CATEGORY_STYLE[key] for key in STYLE_KEYS.values()))
    labels = list(labels)
    labels[1] = 'Accumulation & scaling'

    plt.rcParams.update({'font.family': 'serif', 'font.serif': SERIF_FONTS, 'font.size': 11})
    font = font_manager.FontProperties(family=['serif']).get_name()
    fig, axes = plt.subplots(1, 2, figsize=(7.9, 4.55))
    fig.subplots_adjust(left=.075, right=.925, top=.85, bottom=.22, wspace=.20)
    fig.text(.5, .970, 'DP area by function', ha='center', va='top', fontsize=17, fontweight='bold')
    fig.text(.5, .883, 'T8H16Q32E64 · 1.20 GHz · N12 TT, 0.7 V, 85 °C', ha='center', fontsize=10.5)

    for ax, (key, title) in zip(axes, (('total', 'Full cell area'), ('logic', 'Combinational'))):
        values = values_for(ordered, f'{key}_um2')
        total = sum(values)
        if any(abs(100 * area / total - float(row[f'{key}_percent'])) > 1e-6
               for row, area in zip(ordered, values)):
            raise ValueError(f'Area shares do not reconcile for {key}')
        wedges = donut(ax, values, title, 'µm²', label_size=12, colors=colors)
    fig.legend(wedges, labels, loc='upper center', bbox_to_anchor=(.5, .20), ncol=3,
               frameon=False, fontsize=10, handlelength=1.25, columnspacing=1.5)
    fig.text(.5, .053, 'Full area includes dedicated output registers. Shared registers and ICG are included in Others.',
             ha='center', fontsize=9)
    subject = figure_metadata(source, font)['Description']
    output.parent.mkdir(parents=True, exist_ok=True)
    save_figure(fig, output, 600, {'Title': 'DP area by function', 'Subject': subject, 'CreationDate': None})
    print(f'{output} ({font})')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=SOURCE)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    args = parser.parse_args()
    draw(args.data, args.output)
