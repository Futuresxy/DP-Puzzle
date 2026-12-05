"""Plot the six historical DP area distributions."""
import argparse
import csv
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
FIGURE_DIR = HERE.parents[1]
sys.path.insert(0, str(FIGURE_DIR))
from dp_area_style import (
    CATEGORY_STYLE, COLORS, LABELS, SERIF_FONTS, donut, figure_metadata,
    font_manager, plt, save_figure, values_for,
)


ARCHITECTURES = {
    'dp_top': 'T8H16Q32E64',
    'dp_top_t8h16q32e96': 'T8H16Q32E96',
    'dp_top_t8h16q32e128': 'T8H16Q32E128',
    'dp_top_t8h16q64e128_opt': 'T8H16Q64E128',
    'dp_top_e64': 'E64',
    'dp_top_q32e64': 'Q32E64',
}
MODES = {'bf16': 'BF16', 'mxfp8_e4m3': 'MXFP8 E4M3', 'mxfp4_e2m1': 'MXFP4 E2M1'}
POWER_COLUMNS = {mode: f'{mode}_total_mw' for mode in MODES}
KEY_FIELDS = ('top', 'category')
AREA_FIELDS = (*KEY_FIELDS, 'area_um2')
POWER_FIELDS = (*KEY_FIELDS, *POWER_COLUMNS.values())


def supports(top, mode):
    if top == 'dp_top_e64':
        return mode == 'mxfp4_e2m1'
    return top != 'dp_top_q32e64' or mode != 'bf16'


def read_index(path, fields):
    with path.open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    result = {tuple(row[field] for field in fields): row for row in rows}
    if len(result) != len(rows):
        raise ValueError(f'{path.name} has duplicate keys for {fields}')
    return result


def write_table(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)


def refresh_tables(source_dir, area_output, power_output):
    area = read_index(source_dir / 'seven_functions_area.csv', ('top', 'category'))
    power = read_index(source_dir / 'seven_functions_power.csv', ('top', 'format', 'category'))
    area_keys = {(top, category) for top in ARCHITECTURES for category in CATEGORY_STYLE}
    power_keys = {(top, mode, category) for top, category in area_keys
                  for mode in MODES if supports(top, mode)}
    if set(area) != area_keys or set(power) != power_keys:
        raise ValueError('Expected seven categories for all six areas and 15 supported power points')
    area_rows = {}
    power_rows = {}
    for top in ARCHITECTURES:
        for category, (label, _) in CATEGORY_STYLE.items():
            identity = {'top': top, 'category': label}
            area_rows[top, label] = dict(identity, area_um2=area[top, category]['total_um2'])
            power_row = dict(identity)
            for mode, column in POWER_COLUMNS.items():
                power_row[column] = power[top, mode, category]['total_mw'] if supports(top, mode) else ''
            power_rows[top, label] = power_row
    load_data(area_rows, power_rows)
    write_table(area_output, AREA_FIELDS, area_rows.values())
    write_table(power_output, POWER_FIELDS, power_rows.values())


def load_data(area_table, power_table):
    keys = {(top, label) for top in ARCHITECTURES for label in LABELS}
    if set(area_table) != keys or set(power_table) != keys:
        raise ValueError('Each table needs one row per architecture and category')
    result = {}
    for top in ARCHITECTURES:
        area_rows = [area_table[top, label] for label in LABELS]
        power_rows = [power_table[top, label] for label in LABELS]
        power = {}
        for mode, column in POWER_COLUMNS.items():
            if supports(top, mode):
                power[mode] = values_for(power_rows, column)
            elif any(row[column] for row in power_rows):
                raise ValueError(f'{top} does not support {mode}; leave {column} blank')
        result[top] = (values_for(area_rows, 'area_um2'), power)
    return result


def plot_area(top, area, path, dpi, metadata):
    fig, ax = plt.subplots(figsize=(7.6, 4.5))
    wedges = donut(ax, area, ARCHITECTURES[top], 'µm²')
    ax.legend(wedges, LABELS, loc='center left', bbox_to_anchor=(1, .5),
              frameon=False, labelspacing=.9, handlelength=1.1)
    fig.tight_layout(pad=.3)
    save_figure(fig, path, dpi, metadata)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--area-data', type=Path, default=HERE / 'area.csv')
    parser.add_argument('--power-data', type=Path, default=FIGURE_DIR / 'H16Q32E64_power/power.csv')
    parser.add_argument('--figure-dir', type=Path, default=HERE / 'out')
    parser.add_argument('--refresh-from', type=Path, help='Refresh both tables from an audited functional report directory')
    parser.add_argument('--dpi', type=int, default=600)
    args = parser.parse_args()
    if args.dpi <= 0:
        parser.error('--dpi must be positive')
    if args.area_data.resolve() == args.power_data.resolve():
        parser.error('Area and power require separate CSV files')
    if args.refresh_from is not None:
        refresh_tables(args.refresh_from, args.area_data, args.power_data)
    area_table = read_index(args.area_data, KEY_FIELDS)
    keys = {(top, label) for top in ARCHITECTURES for label in LABELS}
    if set(area_table) != keys:
        raise ValueError('Area table needs one row per architecture and category')
    data = {top: values_for([area_table[top, label] for label in LABELS], 'area_um2')
            for top in ARCHITECTURES}

    plt.rcParams.update({'font.family': 'serif', 'font.serif': SERIF_FONTS, 'font.size': 11})
    font = font_manager.FontProperties(family=['serif']).get_name()
    area_metadata = figure_metadata(args.area_data, font)
    args.figure_dir.mkdir(parents=True, exist_ok=True)
    for top, area in data.items():
        plot_area(top, area, args.figure_dir / f'v19_{top}_area_functions.png', args.dpi, area_metadata)
    print(f'6 area figures in {args.figure_dir} ({font}, {args.dpi} dpi)')


if __name__ == '__main__':
    main()
