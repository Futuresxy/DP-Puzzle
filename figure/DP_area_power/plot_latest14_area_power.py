#!/usr/bin/env python3
"""Plot separate area and total-power figures for the 14 measured DP ratios."""

import argparse
import csv
import os
from pathlib import Path

os.environ.setdefault('MPLCONFIGDIR', '/tmp/dp-area-power-matplotlib')
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Patch, Rectangle


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / 'hw/lab/dp_ratios_1ghz/2026-12-04-v1/data.csv'
OUTPUT_DIR = HERE / 'out'
BASELINE = '1:2:4'
AREA_COLOR = '#DFA0A6'
POWER_REFERENCE = 'mxfp8_e4m3_total_mw'
POWER_SERIES = (
    ('bf16_total_mw', 'BF16', '#8EADC6', ''),
    (POWER_REFERENCE, 'MXFP8 E4M3', '#A1C7C1', '//'),
    ('mxfp4_e2m1_total_mw', 'MXFP4 E2M1', '#F3C58F', '..'),
)
BAR_EDGE = {'edgecolor': '#555D66', 'linewidth': .42}
BASELINE_EDGE = {'facecolor': 'none', 'edgecolor': '#D9A000', 'linewidth': 1.35}
PLOT_STYLE = {'font.family': 'STIXGeneral', 'font.size': 9,
              'pdf.fonttype': 42, 'hatch.linewidth': .45}


def read_measurements(source):
    with source.open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    ratios = [row['ratio'] for row in rows]
    if len(set(ratios)) != len(ratios) or BASELINE not in ratios:
        raise ValueError(f'Expected unique DP ratios including {BASELINE}')
    baseline = rows[ratios.index(BASELINE)]
    return rows, float(baseline['area_um2']) / 1000, float(baseline[POWER_REFERENCE])


def draw_area(axis, rows, offset, width, reference):
    values = [float(row['area_um2']) / 1000 for row in rows]
    bars = axis.bar([index + offset for index in range(len(rows))], values,
                    width=width, color=AREA_COLOR, label='Area (left axis)', **BAR_EDGE)
    axis.bar_label(bars, labels=[f'{value / reference:.2f}×' for value in values],
                   label_type='center', rotation=90, fontsize=7, color='#8B1022')
    axis.set_ylabel('Area (10³ µm²)')


def draw_power(axis, rows, offsets, width, reference):
    for (column, label, color, hatch), offset in zip(POWER_SERIES, offsets):
        points = [(index, row['ratio'], float(row[column]))
                  for index, row in enumerate(rows) if row[column]]
        values = [value for _, _, value in points]
        bars = axis.bar([index + offset for index, _, _ in points], values,
                        width=width, label=label, color=color, hatch=hatch, **BAR_EDGE)
        backdrop = {'facecolor': color, 'edgecolor': 'none', 'pad': .12} if hatch else None
        axis.bar_label(bars, labels=[f'{value / reference:.2f}×' for value in values],
                       label_type='center', rotation=90, fontsize=7, color='black',
                       bbox=backdrop)
        if column == POWER_REFERENCE:
            index = next(index for index, (_, ratio, _) in enumerate(points) if ratio == BASELINE)
            bar = bars[index]
            axis.add_patch(Rectangle(bar.get_xy(), bar.get_width(), bar.get_height(),
                                     **BASELINE_EDGE, zorder=3))
    axis.set_ylabel('Total power (mW)')


def format_axis(axis, rows):
    axis.set_xticks(list(range(len(rows))), [row['ratio'] for row in rows])
    axis.set_xlim(-.5, len(rows) - .5)
    axis.set_ylim(bottom=0)
    axis.set_xlabel('Throughput ratio (H:Q:E)')
    axis.spines[['top', 'right']].set_visible(False)
    axis.tick_params(axis='x', length=0)
    axis.set_axisbelow(True)
    axis.grid(axis='y', color='#E1E6EB', linewidth=.45)


def power_baseline_legend():
    return Patch(**BASELINE_EDGE, label='Power baseline')


def save_plot(figure, output, title, source):
    output.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output.with_suffix('.pdf'),
                   metadata={'Title': title, 'Subject': source.name, 'CreationDate': None})
    figure.savefig(output.with_suffix('.png'), dpi=300,
                   metadata={'Title': title, 'Description': source.name})
    plt.close(figure)


def draw_separate(source, output_dir):
    rows, area_ref, power_ref = read_measurements(source)
    with plt.rc_context(PLOT_STYLE):
        figure, axis = plt.subplots(figsize=(8.2, 2.55), layout='constrained')
        draw_area(axis, rows, 0, .55, area_ref)
        format_axis(axis, rows)
        save_plot(figure, output_dir / 'dp_area_14_ratios_20261204.pdf', 'DP area by throughput ratio', source)

        figure, axis = plt.subplots(figsize=(8.2, 3.05), layout='constrained')
        draw_power(axis, rows, (-.25, 0, .25), .23, power_ref)
        format_axis(axis, rows)
        axis.legend(handles=[*axis.containers, power_baseline_legend()],
                    loc='lower center', bbox_to_anchor=(.5, 1), ncols=4, frameon=False)
        save_plot(figure, output_dir / 'dp_power_14_ratios_20261204.pdf', 'DP total power by throughput ratio', source)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=SOURCE)
    parser.add_argument('--output-dir', type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()
    draw_separate(args.data, args.output_dir)
