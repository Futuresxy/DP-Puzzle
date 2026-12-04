#!/usr/bin/env python3
"""Render the accepted dp_top area breakdown as a vector PDF using Pycairo."""

import argparse
import csv
from pathlib import Path

import cairo


HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / 'hw/dc_syn/records/dp_top_area_breakdown_1200mhz_20261204.csv'
OUTPUT = HERE / 'dp_top_1200mhz_area_breakdown.pdf'
FONT = 'DejaVu Sans'
INK = (0.10, 0.17, 0.24)
MUTED = (0.30, 0.38, 0.44)
LOGIC = (0.13, 0.41, 0.55)
CLOCKED = (0.70, 0.40, 0.12)
SHARED = (0.43, 0.48, 0.53)


def text(ctx, value, x, y, size=11, bold=False, color=INK, align='left'):
    ctx.select_font_face(FONT, cairo.FONT_SLANT_NORMAL,
                         cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
    ctx.set_font_size(size)
    advance = ctx.text_extents(value)[4]
    offset = {'left': 0, 'center': advance / 2, 'right': advance}[align]
    ctx.set_source_rgb(*color)
    ctx.move_to(x - offset, y)
    ctx.show_text(value)


def line(ctx, x1, y1, x2, y2, color, width):
    ctx.set_source_rgb(*color)
    ctx.set_line_width(width)
    ctx.move_to(x1, y1)
    ctx.line_to(x2, y2)
    ctx.stroke()


def draw(source, output):
    with source.open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    rows.sort(key=lambda row: float(row['area_um2']), reverse=True)
    areas = [float(row['area_um2']) for row in rows]
    total = sum(areas)
    if any(area <= 0 for area in areas) or total <= 0:
        raise ValueError('Area table must contain positive areas')
    if any(abs(100 * area / total - float(row['area_percent'])) > 1e-6 for row, area in zip(rows, areas)):
        raise ValueError('Area shares do not reconcile to the cell total')

    width = 735
    step = 21
    row_top = 113
    row_bottom = row_top + step * len(rows)
    height = row_bottom + 65
    bar_left, bar_width = 270, 260
    area_x, share_x = 638, 703
    scale = ((max(areas) * 100 / total) // 5 + 1) * 5
    output.parent.mkdir(parents=True, exist_ok=True)
    surface = cairo.PDFSurface(str(output), width, height)
    ctx = cairo.Context(surface)
    ctx.set_source_rgb(1, 1, 1)
    ctx.paint()

    text(ctx, 'dp_top cell area by function', 30, 39, size=23, bold=True)
    text(ctx, 'T8H16Q32E64  ·  N12 TT  ·  1.20 GHz  ·  0.7 V  ·  85 °C', 30, 61, color=MUTED)
    text(ctx, f'{total:,.2f} µm² total', share_x, 43, size=14, bold=True, align='right')
    text(ctx, 'Functional block', 30, 102, size=10, bold=True)
    text(ctx, 'Area (µm²)', area_x, 102, size=10, bold=True, align='right')
    text(ctx, 'Share', share_x, 102, size=10, bold=True, align='right')

    for tick in range(0, int(scale) + 1, 5):
        x = bar_left + bar_width * tick / scale
        line(ctx, x, row_top, x, row_bottom, (0.87, 0.90, 0.92), 0.55)
        text(ctx, f'{tick}%', x, row_bottom + 17, size=9, color=MUTED, align='center')

    for index, (row, area) in enumerate(zip(rows, areas)):
        y = row_top + (index + 0.5) * step
        share = 100 * area / total
        kind = row['category']
        color = CLOCKED if kind in ('pipeline', 'icg') else SHARED if kind == 'shared' else LOGIC
        ctx.set_source_rgb(*color)
        ctx.rectangle(bar_left, y - 4.8, bar_width * share / scale, 9.6)
        ctx.fill()
        text(ctx, row['label'], 30, y + 3.8, size=10.6)
        text(ctx, f'{area:,.2f}', area_x, y + 3.8, size=10.6, align='right')
        text(ctx, f'{share:.2f}%', share_x, y + 3.8, size=10.6, align='right')

    line(ctx, 30, row_bottom + 31, share_x, row_bottom + 31, (0.85, 0.89, 0.91), 0.6)
    text(ctx, 'Post-synthesis standard cells before CTS and routing.  DC run dc_dp_top_12041740.',
         30, row_bottom + 49, size=9.4, color=MUTED)
    surface.finish()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, default=SOURCE)
    parser.add_argument('--output', type=Path, default=OUTPUT)
    args = parser.parse_args()
    draw(args.data, args.output)
