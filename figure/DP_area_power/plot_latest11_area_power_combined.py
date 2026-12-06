#!/usr/bin/env python3
"""Compare area and total power of the 11 measured 1:x:x DP ratios in one figure."""

import argparse
import math
from pathlib import Path

from plot_latest14_area_power import (
    OUTPUT_DIR, PLOT_STYLE, POWER_SERIES, SOURCE, draw_area, draw_power, format_axis,
    plt, power_baseline_legend, read_measurements, save_plot,
)
from matplotlib.ticker import MultipleLocator


OUTPUT = OUTPUT_DIR / 'dp_area_power_11_ratios_20261204.pdf'


def draw_combined(source, output):
    rows, area_ref, power_ref = read_measurements(source)
    rows = [row for row in rows if row['ratio'].startswith('1:')]
    if len(rows) != 11:
        raise ValueError('Expected 11 DP ratios of the form 1:x:x')
    largest_area = max(float(row['area_um2']) / 1000 for row in rows)
    largest_power = max(float(row[column]) for row in rows for column, *_ in POWER_SERIES)
    axis_max = 10 * math.ceil(1.08 * max(largest_area, largest_power) / 10)
    pitch, width = .222, .204

    with plt.rc_context(PLOT_STYLE):
        figure, area_ax = plt.subplots(figsize=(7.7, 2.36))
        figure.subplots_adjust(left=.071, right=.928, bottom=.19, top=.87)
        power_ax = area_ax.twinx()
        draw_area(area_ax, rows, -1.5 * pitch, width, area_ref)
        draw_power(power_ax, rows, (-.5 * pitch, .5 * pitch, 1.5 * pitch), width, power_ref)
        format_axis(area_ax, rows)
        power_ax.spines[['top', 'left', 'bottom']].set_visible(False)
        for axis in (area_ax, power_ax):
            axis.set_ylim(0, axis_max)
            axis.yaxis.set_major_locator(MultipleLocator(10))
            axis.tick_params(axis='y', length=2.1, width=.55, pad=2)

        figure.legend(handles=[*area_ax.containers, *power_ax.containers, power_baseline_legend()],
                      loc='upper center', bbox_to_anchor=(.5, .995), ncols=5, frameon=False,
                      handlelength=1.15, handletextpad=.35, columnspacing=1.15)
        save_plot(figure, output, 'DP area and total power by throughput ratio', source)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=SOURCE)
    parser.add_argument('--output', type=Path, default=OUTPUT,
                        help='Output path used as the shared stem for PDF and PNG')
    args = parser.parse_args()
    draw_combined(args.data, args.output)
